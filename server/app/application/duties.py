"""Use cases: duties. A team job (seeking an opponent, booking the pitch, bringing water…) that goes round a list of
members on a repeating schedule: every week on a day, every 2 weeks, or every month (a day of the month or the nth
weekday). The list's order is the turn order: the first person does the first date, then the next, and round again.

Turns are written ahead (the next few dates), so a manager can swap one: the person who takes it over gives theirs
back, so nobody does more turns than the rotation says. Changing the list or the schedule redoes the turns after
today, carrying on from whoever did the last one.

A long-term duty (`every="ongoing"`, e.g. keeping the team's balls) has no dates: one person holds it until a
manager hands it on, to the next person on the list or to anyone. Each holder is a turn whose day is the day they
took it over; the last one is the current holder. These are listed first, above the repeating ones."""
from datetime import date, timedelta

from ..domain.entities import Duty, DutyTurn, Team
from ..domain.errors import DomainError, invalid
from ..domain.rules import schedule_dates
from .access import get_team, manager_team
from .people import audit
from .ports import Deps, UnitOfWork

EVERY = ("weekly", "biweekly", "monthly", "ongoing")
MAX_DUTIES = 20
MAX_NAME = 60
MAX_PEOPLE = 50
AHEAD_TURNS = 4          # each duty always has its next 4 dates written
LOOK_DAYS = 400          # how far a schedule is searched for those dates


def check_schedule(every, weekday=None, nth=None, mday=None, anchor=None) -> dict:
    """The schedule fields, cleaned like a match calendar's; anything else is refused."""
    if every == "ongoing":
        return {"every": "ongoing", "weekday": None, "nth": None, "mday": None, "anchor": None}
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


def _after(order: list[int], prev: DutyTurn | None) -> int | None:
    """Whose turn the rotation was at with `prev`; if a new list dropped them, whoever did that turn."""
    if not prev:
        return None
    return prev.rot_member_id if prev.rot_member_id in order else prev.member_id


def _active(uow: UnitOfWork, duty: Duty) -> set[int]:
    return {m.id for m in uow.members.of_team(duty.team_id, active_only=True)}  # a stand-in may be off the list


def reassign(uow: UnitOfWork, duty: Duty, turns: list, prev: DutyTurn | None) -> None:
    """Give `turns` (in date order) to the list in turn order, carrying on after `prev`. Swaps among them go."""
    order, active = list(duty.members or []), _active(uow, duty)
    after = _after(order, prev)
    for t in turns:
        who = next_member(order, active, after)
        if who is None:
            return
        t.member_id = t.rot_member_id = who
        after = who


def hand_to(uow: UnitOfWork, duty: Duty, who: int, today: date, now) -> DutyTurn:
    """A long-term duty's new holder from today (a second change the same day replaces the first)."""
    last = uow.turns.last(duty.id)
    if last and last.day >= today:
        last.member_id = last.rot_member_id = who
        return last
    t = DutyTurn(team_id=duty.team_id, duty_id=duty.id, day=today, member_id=who, rot_member_id=who, created_at=now)
    uow.turns.add(t)
    return t


def fill_ongoing(uow: UnitOfWork, duty: Duty, today: date, now) -> int:
    """A long-term duty always has a holder still on the team: the first on the list at the start, and the next
    one on the list if the holder leaves the team."""
    order, active = list(duty.members or []), _active(uow, duty)
    last = uow.turns.last(duty.id)
    if last and last.member_id in active:
        return 0
    who = next_member(order, active, _after(order, last))
    if who is None:
        return 0
    hand_to(uow, duty, who, today, now)
    return 1


def fill(uow: UnitOfWork, duty: Duty, today: date, now) -> int:
    """Write the duty's next dates until it has AHEAD_TURNS from today. A turn ahead given to someone who has
    since left the team is handed on from there, the later ones too. Idempotent; the caller commits."""
    if duty.every == "ongoing":
        return fill_ongoing(uow, duty, today, now)
    order = list(duty.members or [])
    active = _active(uow, duty)
    ahead = uow.turns.of_duty(duty.id, today)
    gone = next((i for i, x in enumerate(ahead) if x.day > today and x.member_id not in active), None)
    changed = 0
    if gone is not None:
        prev = ahead[gone - 1] if gone else _before(uow, duty, ahead[gone].day)
        reassign(uow, duty, ahead[gone:], prev)
        changed += len(ahead) - gone
    if not active & set(order) or len(ahead) >= AHEAD_TURNS:
        return changed
    last = uow.turns.last(duty.id)
    start = max(today, last.day + timedelta(days=1)) if last else today
    after = _after(order, last)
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


def _before(uow: UnitOfWork, duty: Duty, day: date) -> DutyTurn | None:
    """The duty's last turn before that day."""
    earlier = [t for t in uow.turns.of_duty(duty.id) if t.day < day]
    return earlier[-1] if earlier else None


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
        names = self._names(uow, team)
        if x.every != "ongoing":
            return duty_dict(x, names, uow.turns.of_duty(x.id, self._today())[:AHEAD_TURNS])
        last = uow.turns.last(x.id)
        holder = last if last and last.member_id in names else None
        order = list(x.members or [])
        up = next_member(order, set(names), _after(order, holder)) if holder else None
        return {**duty_dict(x, names, []),
                "holder": {"member_id": holder.member_id, "name": names[holder.member_id],
                           "since": holder.day.isoformat()} if holder else None,
                "up_next": {"member_id": up, "name": names[up]} if up and up != holder.member_id else None}

    def _fill_all(self, uow, team: Team) -> list[Duty]:
        """The team's duties, long-term ones first (pinned above the repeating ones), each with its dates written."""
        duties = sorted(uow.duties.of_team(team.id), key=lambda x: (x.every != "ongoing", x.id))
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
        duties = {x.id: x for x in uow.duties.of_team(team.id) if x.every != "ongoing"}
        names = self._names(uow, team)
        return [{**turn_dict(t, names), "duty": duties[t.duty_id].name}
                for t in uow.turns.between(team.id, start, end) if t.duty_id in duties and t.member_id in names]

    # ---- changing (managers) ----

    def add(self, team_id: int, actor: int, name: str, member_ids: list, every: str, weekday: int | None = None,
            nth: int | None = None, mday: int | None = None, anchor: date | None = None) -> dict:
        """A new duty; its first dates go to the list in order, starting today. A long-term one
        (`every="ongoing"`) goes to the first on the list from today."""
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
            was_ongoing = x.every == "ongoing"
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
                if was_ongoing and x.every == "ongoing":  # the holder keeps it if still on the list
                    last = uow.turns.last(x.id)
                    if last and last.member_id not in x.members:
                        who = next_member(list(x.members), _active(uow, x), None)
                        if who is not None:
                            hand_to(uow, x, who, today, self.d.clock.now())
                else:
                    for t in uow.turns.of_duty(x.id, today + timedelta(days=0 if x.every == "ongoing" or was_ongoing else 1)):
                        uow.turns.remove(t)
                    uow.flush()
                    fill(uow, x, today, self.d.clock.now())
            audit(uow, self.d.clock, team.id, actor, "duty.update", target=x.name, before=before,
                  after={"name": x.name, "people": len(x.members or []),
                         "what": [k for k, v in (("name", name), ("members", member_ids), ("schedule", schedule))
                                  if v is not None]})
            uow.commit()
            return self._view(uow, team, x)

    def handover(self, team_id: int, actor: int, duty_id: int, member_id: int | None = None) -> dict:
        """A long-term duty's holder can't keep it: from today it's `member_id`'s, or the next one on the list's.
        The next handover carries on after the new holder."""
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            x = self._duty(uow, team, duty_id)
            if x.every != "ongoing":
                raise DomainError(400, "duty_not_ongoing")
            names, order = self._names(uow, team), list(x.members or [])
            last = uow.turns.last(x.id)
            was = last.member_id if last and last.member_id in names else None
            if member_id is None:
                member_id = next_member(order, set(names), _after(order, last))
            if not isinstance(member_id, int) or member_id not in names:
                raise DomainError(404, "not_found")
            if member_id == was:
                raise DomainError(409, "duty_same_person")
            hand_to(uow, x, member_id, self._today(), self.d.clock.now())
            audit(uow, self.d.clock, team.id, actor, "duty.handover", target=x.name,
                  after={"from": names.get(was), "to": names[member_id]})
            uow.commit()
            return {"duty": self._view(uow, team, x), "name": x.name, "from": names.get(was), "to": names[member_id]}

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
            if x.every == "ongoing":
                raise DomainError(400, "duty_not_ongoing")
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
