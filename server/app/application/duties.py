"""Use cases: duties. A team job (seeking an opponent, booking the pitch, bringing water…) that goes round a list of
members on a repeating schedule: every week on a day, every 2 weeks, or every month (a day of the month or the nth
weekday). The list's order is the turn order: the first person does the first date, then the next, and round again.

Turns are written ahead (the next few dates), so a manager can swap one: the person who takes it over gives theirs
back, so nobody does more turns than the rotation says. Changing the list or the schedule redoes the turns after
today, carrying on from whoever did the last one.

A date can be off (a holiday, rain): it is kept in the duty's `skips` with a note, and that turn and the ones after
move to the next date, so nobody loses a turn. Putting the date back moves them forward again.

A long-term duty (`every="ongoing"`, e.g. keeping the team's balls) has no dates and no turns: everyone on its
list holds it at the same time, until a manager takes them off (or they leave the team). Each holder has one turn
whose day is the day they started. These are listed first, above the repeating ones."""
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
MAX_NOTE = 100           # why a date is off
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


def dates_from(duty: Duty, start: date, n: int) -> list[date]:
    """The duty's next `n` dates from `start`, leaving out the ones that are off."""
    off = duty.skips or {}
    return [d for d in schedule_dates(duty, start, start + timedelta(days=LOOK_DAYS)) if d.isoformat() not in off][:n]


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


def fill_ongoing(uow: UnitOfWork, duty: Duty, today: date, now) -> int:
    """A long-term duty's holders are its list, less anyone who left the team; each has a turn dated from when
    they started holding it."""
    active = _active(uow, duty)
    want = [m for m in (duty.members or []) if m in active]
    have = {t.member_id: t for t in uow.turns.of_duty(duty.id)}
    changed = 0
    for m, t in have.items():
        if m not in want:
            uow.turns.remove(t)
            changed += 1
    for m in want:
        if m not in have:
            uow.turns.add(DutyTurn(team_id=duty.team_id, duty_id=duty.id, day=today, member_id=m, rot_member_id=m,
                                   created_at=now))
            changed += 1
    if changed:
        uow.flush()
    return changed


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
    for d in dates_from(duty, start, AHEAD_TURNS - len(ahead)):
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
    the turns after today close up on the schedule's dates (undoing a date off can leave a hole), and every duty
    gets its next dates again. Commits."""
    today = d.clock.local_now().date()
    live = {x.id: x for x in uow.duties.of_team(team.id)}
    seen = set()
    for t in uow.turns.between(team.id, today, today + timedelta(days=LOOK_DAYS * 3)):
        # a repeating duty has one person per date; a long-term one one turn per holder
        k = (t.duty_id, t.member_id if t.duty_id in live and live[t.duty_id].every == "ongoing" else t.day)
        if t.duty_id not in live or k in seen:
            uow.turns.remove(t)
        seen.add(k)
    uow.flush()
    for x in live.values():
        if x.every != "ongoing":
            tomorrow = today + timedelta(days=1)
            ahead = uow.turns.of_duty(x.id, tomorrow)
            for turn, day in zip(ahead, dates_from(x, tomorrow, len(ahead))):
                turn.day = day
            uow.flush()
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
        if x.every != "ongoing":  # the turn still running (the last date before today) shows above the coming ones
            today = self._today()
            last = _before(uow, x, today)
            # dates off: the coming ones, and the one that has just been (until the next turn's date)
            off = [k for k in sorted(x.skips or {}) if k >= today.isoformat() or not last or k > last.day.isoformat()]
            resting = any(k <= today.isoformat() for k in off)  # the last turn ended when the date off came
            return {**duty_dict(x, names, uow.turns.of_duty(x.id, today)[:AHEAD_TURNS]),
                    "current": turn_dict(last, names) if last and last.member_id in names and not resting else None,
                    "off": [{"day": k, "note": x.skips[k]} for k in off]}
        since = {t.member_id: t.day for t in uow.turns.of_duty(x.id)}
        return {**duty_dict(x, names, []),
                "holders": [{"member_id": m, "name": names[m], "since": since[m].isoformat()}
                            for m in (x.members or []) if m in names and m in since]}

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
        (`every="ongoing"`) is held by everyone on the list from today."""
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
            before_ids = list(x.members or [])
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
                if schedule is not None and x.skips:  # dates off ahead belonged to the old schedule
                    x.skips = {k: v for k, v in x.skips.items() if k <= today.isoformat()} or None
                if x.every != "ongoing":
                    for t in uow.turns.of_duty(x.id, today + timedelta(days=1)):
                        uow.turns.remove(t)
                    uow.flush()
                fill(uow, x, today, self.d.clock.now())
            audit(uow, self.d.clock, team.id, actor, "duty.update", target=x.name, before=before,
                  after={"name": x.name, "people": len(x.members or []),
                         "what": [k for k, v in (("name", name), ("members", member_ids), ("schedule", schedule))
                                  if v is not None]})
            uow.commit()
            names = self._names(uow, team)
            old, new = set(before_ids), set(x.members or [])
            return {**self._view(uow, team, x), "added": [names[m] for m in x.members or [] if m not in old and m in names],
                    "removed": [names[m] for m in before_ids if m not in new and m in names]}

    def release(self, team_id: int, actor: int, duty_id: int, member_id: int) -> dict:
        """Someone no longer holds a long-term duty: they come off its list; the others keep holding it."""
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            x = self._duty(uow, team, duty_id)
            if x.every != "ongoing":
                raise DomainError(400, "duty_not_ongoing")
            if member_id not in (x.members or []):
                raise DomainError(404, "not_found")
            name = self._names(uow, team).get(member_id, "?")
            x.members = [m for m in x.members if m != member_id]
            fill(uow, x, self._today(), self.d.clock.now())
            audit(uow, self.d.clock, team.id, actor, "duty.release", target=x.name, after={"who": name})
            uow.commit()
            return {"duty": self._view(uow, team, x), "name": x.name, "who": name}

    def start_from(self, team_id: int, actor: int, duty_id: int, member_id: int) -> dict:
        """The rotation starts again from `member_id` on the next date: the list turns round so they are first
        (whoever was before them moves to the end, keeping the order), and the coming dates are handed out again
        from them. E.g. the first on the list already did it early: start from the second."""
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            x = self._duty(uow, team, duty_id)
            if x.every == "ongoing":
                raise DomainError(400, "duty_not_repeating")
            order = list(x.members or [])
            if member_id not in order:
                raise DomainError(404, "not_found")
            i = order.index(member_id)
            x.members = order[i:] + order[:i]
            today = self._today()
            reassign(uow, x, uow.turns.of_duty(x.id, today), None)
            fill(uow, x, today, self.d.clock.now())
            names = self._names(uow, team)
            audit(uow, self.d.clock, team.id, actor, "duty.start", target=x.name, after={"who": names.get(member_id)})
            uow.commit()
            return {"duty": self._view(uow, team, x), "name": x.name, "who": names.get(member_id)}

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

    def _open_turn(self, uow, team: Team, turn_id) -> tuple[Duty, DutyTurn]:
        """A turn a manager may still change: a coming one, or the one still running (the last before today)."""
        t = uow.turns.get(turn_id) if isinstance(turn_id, int) and not isinstance(turn_id, bool) else None
        if not t or t.team_id != team.id:
            raise DomainError(404, "not_found")
        x = self._duty(uow, team, t.duty_id)
        if x.every == "ongoing":
            raise DomainError(400, "duty_not_repeating")
        today = self._today()
        if t.day < today and _before(uow, x, today).id != t.id:
            raise DomainError(404, "not_found")
        return x, t

    def skip(self, team_id: int, actor: int, turn_id: int, note: str | None = None) -> dict:
        """This turn's date is off (a holiday…): it and every turn after it move to the next date, swaps included."""
        note = " ".join((note or "").split())[:MAX_NOTE] or None
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            x, t = self._open_turn(uow, team, turn_id)
            fill(uow, x, self._today(), self.d.clock.now())
            uow.flush()
            day = t.day
            x.skips = {**(x.skips or {}), day.isoformat(): note}
            turns = uow.turns.of_duty(x.id, day)
            days = [o.day for o in turns[1:]] + dates_from(x, turns[-1].day + timedelta(days=1), 1)
            if len(days) < len(turns):
                raise invalid()
            for o, d in zip(turns, days):
                o.day = d
            audit(uow, self.d.clock, team.id, actor, "duty.skip", target=f"{x.name} {day:%d/%m}", after={"note": note})
            uow.commit()
            return {"duty": self._view(uow, team, x), "name": x.name, "day": day.isoformat(), "note": note,
                    "who": self._names(uow, team).get(t.member_id, "?"), "to_day": t.day.isoformat()}

    def unskip(self, team_id: int, actor: int, duty_id: int, day: date) -> dict:
        """A date that was off is on again: the turns after it move forward one date each."""
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            x = self._duty(uow, team, duty_id)
            fill(uow, x, self._today(), self.d.clock.now())
            uow.flush()
            if day.isoformat() not in [o["day"] for o in self._view(uow, team, x).get("off", [])]:
                raise DomainError(404, "not_found")
            x.skips = {k: v for k, v in x.skips.items() if k != day.isoformat()} or None
            turns = uow.turns.of_duty(x.id, day)
            for o, d in zip(turns, [day] + [o.day for o in turns[:-1]]):
                o.day = d
            fill(uow, x, self._today(), self.d.clock.now())
            audit(uow, self.d.clock, team.id, actor, "duty.unskip", target=f"{x.name} {day:%d/%m}")
            uow.commit()
            return {"duty": self._view(uow, team, x), "name": x.name, "day": day.isoformat(),
                    "who": self._names(uow, team).get(turns[0].member_id, "?") if turns else None}

    def swap(self, team_id: int, actor: int, turn_id: int, member_id: int) -> dict:
        """`member_id` does this turn instead. If they have a turn of this duty ahead, the first person takes that
        one (the nearest after this date, else the nearest before), so both keep their number of turns; if not,
        they just stand in."""
        if not isinstance(turn_id, int) or not isinstance(member_id, int):
            raise invalid()
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            today = self._today()
            x, t = self._open_turn(uow, team, turn_id)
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
