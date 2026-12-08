"""Use cases: duties. A team job (seeking an opponent, booking the pitch, bringing water…) that goes round a list of
members on a repeating schedule: every week on a day, every 2 weeks, or every month (a day of the month or the nth
weekday). The list's order is the turn order: the first person does the first date, then the next, and round again.

Turns are written ahead (the next few dates), so a manager can swap one: the person who takes it over gives theirs
back, so nobody does more turns than the rotation says. Changing the list or the schedule redoes the turns after
today, carrying on from whoever did the last one."""
from datetime import date, timedelta

from ..domain.entities import Duty, DutyTurn, Team
from ..domain.errors import DomainError, invalid
from ..domain.rules import schedule_dates
from .access import get_team, manager_team
from .people import audit
from .ports import Deps, UnitOfWork

EVERY = ("weekly", "biweekly", "monthly")
MAX_DUTIES = 20
MAX_NAME = 60
MAX_PEOPLE = 50
AHEAD_TURNS = 4          # each duty always has its next 4 dates written
LOOK_DAYS = 400          # how far a schedule is searched for those dates


def check_schedule(every, weekday=None, nth=None, mday=None, anchor=None) -> dict:
    """The schedule fields, cleaned like a match calendar's; anything else is refused."""
    ok = every in EVERY and (
        (every == "weekly" and weekday in range(7)) or
        (every == "biweekly" and isinstance(anchor, date)) or
        (every == "monthly" and ((isinstance(mday, int) and not isinstance(mday, bool) and 1 <= mday <= 31) or
                                 (weekday in range(7) and nth in (1, 2, 3, 4, -1)))))
    if not ok:
        raise invalid()
    by_day = every == "monthly" and mday
    return {"every": every, "weekday": anchor.weekday() if every == "biweekly" else None if by_day else weekday,
            "nth": nth if every == "monthly" and not by_day else None, "mday": mday if by_day else None,
            "anchor": anchor if every == "biweekly" else None}


def clean_name(name) -> str:
    if not isinstance(name, str):
        raise invalid()
    name = " ".join(name.split())
    if not name or len(name) > MAX_NAME:
        raise DomainError(400, "duty_name")
    return name


def _ids(member_ids) -> list[int]:
    if not isinstance(member_ids, list) or not all(isinstance(i, int) and not isinstance(i, bool) for i in member_ids):
        raise invalid()
    ids = list(dict.fromkeys(member_ids))
    if not 1 <= len(ids) <= MAX_PEOPLE:
        raise DomainError(400, "duty_people")
    return ids


def next_member(order: list[int], active: set[int], after: int | None) -> int | None:
    """Whose turn comes after `after` in the list, skipping people who left; the first one when `after` isn't
    in the list (or there was no turn yet)."""
    if not order:
        return None
    start = order.index(after) + 1 if after in order else 0
    for k in range(len(order)):
        m = order[(start + k) % len(order)]
        if m in active:
            return m
    return None


def fill(uow: UnitOfWork, duty: Duty, today: date, now) -> int:
    """Write the duty's next dates until it has AHEAD_TURNS from today. A turn ahead given to someone who has
    since left the team (or the list) is redone from there. Idempotent; the caller commits."""
    order = list(duty.members or [])
    active = {m.id for m in uow.members.of_team(duty.team_id, active_only=True)}  # a stand-in may be off the list
    ahead = uow.turns.of_duty(duty.id, today)
    gone = next((i for i, x in enumerate(ahead) if x.day > today and x.member_id not in active), None)
    changed = 0
    if gone is not None:
        for x in ahead[gone:]:
            uow.turns.remove(x)
            changed += 1
        ahead = ahead[:gone]
        uow.flush()
    if not active & set(order) or len(ahead) >= AHEAD_TURNS:
        return changed
    last = uow.turns.last(duty.id)
    start = max(today, last.day + timedelta(days=1)) if last else today
    # after whose turn the rotation was at; if a new list dropped them, after whoever did that last turn
    after = (last.rot_member_id if last.rot_member_id in order else last.member_id) if last else None
    for d in schedule_dates(duty, start, start + timedelta(days=LOOK_DAYS)):
        if len(ahead) >= AHEAD_TURNS:
            break
        who = next_member(order, active, after)
        t = DutyTurn(team_id=duty.team_id, duty_id=duty.id, day=d, member_id=who, rot_member_id=who, created_at=now)
        uow.turns.add(t)
        ahead.append(t)
        after = who
        changed += 1
    return changed


def tidy(uow: UnitOfWork, d: Deps, team: Team) -> None:
    """After an undo: turns ahead of a duty that's gone are dropped, a date written twice keeps its first turn,
    and every duty gets its next dates again. Commits."""
    today = d.clock.local_now().date()
    live = {x.id: x for x in uow.duties.of_team(team.id)}
    seen = set()
    for t in uow.turns.between(team.id, today, today + timedelta(days=LOOK_DAYS * 3)):
        if t.duty_id not in live or (t.duty_id, t.day) in seen:
            uow.turns.remove(t)
        seen.add((t.duty_id, t.day))
    uow.flush()
    for x in live.values():
        fill(uow, x, today, d.clock.now())
    uow.commit()


def turn_dict(t: DutyTurn, names: dict) -> dict:
    return {"id": t.id, "day": t.day.isoformat(), "member_id": t.member_id, "name": names.get(t.member_id, "?"),
            "swapped": t.member_id != t.rot_member_id}


def duty_dict(x: Duty, names: dict, turns: list) -> dict:
    return {"id": x.id, "name": x.name, "every": x.every, "weekday": x.weekday, "nth": x.nth, "mday": x.mday,
            "anchor": x.anchor.isoformat() if x.anchor else None,
            "members": [{"id": m, "name": names.get(m, "?")} for m in (x.members or []) if m in names],
            "next": [turn_dict(t, names) for t in turns]}


class DutyUseCases:
    def __init__(self, d: Deps):
        self.d = d

    def _today(self) -> date:
        return self.d.clock.local_now().date()

    def _duty(self, uow, team: Team, duty_id) -> Duty:
        x = uow.duties.get(duty_id) if isinstance(duty_id, int) and not isinstance(duty_id, bool) else None
        if not x or x.team_id != team.id or not x.active:
            raise DomainError(404, "not_found")
        return x

    def _names(self, uow, team: Team) -> dict:
        """Active members' names (people who left drop out of every list)."""
        return {m.id: m.name for m in uow.members.of_team(team.id, active_only=True)}

    def _members(self, uow, team: Team, ids: list[int]) -> list[int]:
        have = {m.id for m in uow.members.of_team(team.id, active_only=True, ids=ids)}
        if set(ids) - have:
            raise DomainError(404, "not_found")
        return ids

    def _view(self, uow, team: Team, x: Duty) -> dict:
        return duty_dict(x, self._names(uow, team), uow.turns.of_duty(x.id, self._today())[:AHEAD_TURNS])

    def _fill_all(self, uow, team: Team) -> list[Duty]:
        duties = uow.duties.of_team(team.id)
        if sum(fill(uow, x, self._today(), self.d.clock.now()) for x in duties):
            uow.commit()
        return duties

    # ---- reading (everyone) ----

    def show(self, team_id: int, actor: int | None) -> dict:
        """Every duty with its list and next dates."""
        with self.d.uow() as uow:
            team = get_team(uow, team_id)
            duties = self._fill_all(uow, team)
            return {"duties": [self._view(uow, team, x) for x in duties],
                    "can_edit": bool(actor and uow.admins.role_of(team.id, actor))}

    def get(self, team_id: int, actor: int | None, duty_id: int) -> dict:
        with self.d.uow() as uow:
            team = get_team(uow, team_id)
            x = self._duty(uow, team, duty_id)
            if fill(uow, x, self._today(), self.d.clock.now()):
                uow.commit()
            return self._view(uow, team, x)

    def turns_between(self, uow: UnitOfWork, team: Team, start: date, end: date) -> list[dict]:
        """For the reminders: each turn in those days, with the duty's name and who does it."""
        duties = {x.id: x for x in uow.duties.of_team(team.id)}
        names = self._names(uow, team)
        return [{**turn_dict(t, names), "duty": duties[t.duty_id].name}
                for t in uow.turns.between(team.id, start, end) if t.duty_id in duties and t.member_id in names]

    # ---- changing (managers) ----

    def add(self, team_id: int, actor: int, name: str, member_ids: list, every: str, weekday: int | None = None,
            nth: int | None = None, mday: int | None = None, anchor: date | None = None) -> dict:
        """A new duty; its first dates go to the list in order, starting today."""
        name, ids, sched = clean_name(name), _ids(member_ids), check_schedule(every, weekday, nth, mday, anchor)
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            if len(uow.duties.of_team(team.id)) >= MAX_DUTIES:
                raise DomainError(400, "too_many_duties")
            x = Duty(team_id=team.id, name=name, members=self._members(uow, team, ids), created_at=self.d.clock.now(),
                     **sched)
            uow.duties.add(x)
            uow.flush()
            fill(uow, x, self._today(), self.d.clock.now())
            audit(uow, self.d.clock, team.id, actor, "duty.add", target=name, after={"people": len(ids)})
            uow.commit()
            return self._view(uow, team, x)

    def update(self, team_id: int, actor: int, duty_id: int, name: str | None = None, member_ids: list | None = None,
               schedule: dict | None = None) -> dict:
        """Rename, or give a new list (its order is the new turn order) or a new schedule. A new list or schedule
        redoes the dates after today, carrying on after whoever had the last turn kept."""
        if name is None and member_ids is None and schedule is None:
            raise invalid()
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            x = self._duty(uow, team, duty_id)
            before = {"name": x.name, "people": len(x.members or [])}
            if name is not None:
                x.name = clean_name(name)
            if member_ids is not None or schedule is not None:
                if member_ids is not None:
                    x.members = self._members(uow, team, _ids(member_ids))
                if schedule is not None:
                    if not isinstance(schedule, dict):
                        raise invalid()
                    for k, v in check_schedule(**schedule).items():
                        setattr(x, k, v)
                today = self._today()
                for t in uow.turns.of_duty(x.id, today + timedelta(days=1)):
                    uow.turns.remove(t)
                uow.flush()
                fill(uow, x, today, self.d.clock.now())
            audit(uow, self.d.clock, team.id, actor, "duty.update", target=x.name, before=before,
                  after={"name": x.name, "people": len(x.members or []),
                         "what": [k for k, v in (("name", name), ("members", member_ids), ("schedule", schedule))
                                  if v is not None]})
            uow.commit()
            return self._view(uow, team, x)

    def delete(self, team_id: int, actor: int, duty_id: int) -> dict:
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            x = self._duty(uow, team, duty_id)
            x.active = False
            for t in uow.turns.of_duty(x.id, self._today()):
                uow.turns.remove(t)
            audit(uow, self.d.clock, team.id, actor, "duty.delete", target=x.name)
            uow.commit()
            return {"id": x.id, "name": x.name}

    def swap(self, team_id: int, actor: int, turn_id: int, member_id: int) -> dict:
        """`member_id` does this turn instead. If they have a turn of this duty ahead, the first person takes that
        one (the nearest after this date, else the nearest before), so both keep their number of turns; if not,
        they just stand in."""
        if not isinstance(turn_id, int) or not isinstance(member_id, int):
            raise invalid()
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            t = uow.turns.get(turn_id)
            today = self._today()
            if not t or t.team_id != team.id or t.day < today:
                raise DomainError(404, "not_found")
            x = self._duty(uow, team, t.duty_id)
            names = self._names(uow, team)
            if member_id not in names:
                raise DomainError(404, "not_found")
            if member_id == t.member_id:
                raise DomainError(409, "duty_same_person")
            theirs = [o for o in uow.turns.of_duty(x.id, today) if o.id != t.id and o.member_id == member_id]
            other = next((o for o in theirs if o.day > t.day), None) or (theirs[-1] if theirs else None)
            was = t.member_id
            t.member_id = member_id
            if other:
                other.member_id = was
            audit(uow, self.d.clock, team.id, actor, "duty.swap", target=f"{x.name} {t.day:%d/%m}",
                  after={"from": names.get(was), "to": names.get(member_id)})
            uow.commit()
            return {"duty": self._view(uow, team, x), "name": x.name, "day": t.day.isoformat(),
                    "from": names.get(was, "?"), "to": names[member_id],
                    "other_day": other.day.isoformat() if other else None}
