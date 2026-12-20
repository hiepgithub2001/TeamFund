"""Use cases: the match calendar. Matches one by one or pasted many at a time, repeating calendars that fill
matches ahead, cancelling with a reason. Each match can carry money a manager records on it: spending
(pitch, water, paying the opponent…) and income (the opponent paying, a prize…), counted in the fund."""
from datetime import date, timedelta

from ..domain.entities import Bill, Expense, Match, MatchSchedule, Payment, Team
from .contacts import same
from ..domain.errors import DomainError, invalid
from ..domain.rules import MATCH_FILL_DAYS, MAX_FEE, MAX_MATCHES_AT_ONCE, fold, schedule_dates, split_share
from . import billing
from .access import get_team, manager_team
from .people import audit, display_name
from .ports import Deps, UnitOfWork

TEXT_LIMITS = {"place": 100, "opponent": 100, "note": 255, "reason": 255}
EVERY = ("weekly", "biweekly", "monthly")
MAX_SCHEDULES = 20  # room for one calendar per regular opponent


def _time(v) -> str | None:
    """"19:00" or None; anything else is refused."""
    if v is None:
        return None
    if not (isinstance(v, str) and len(v) == 5 and v[2] == ":" and v[:2].isdigit() and v[3:].isdigit()
            and int(v[:2]) < 24 and int(v[3:]) < 60):
        raise invalid()
    return v


def _text(field: str, v) -> str | None:
    if v is None:
        return None
    if not isinstance(v, str):
        raise invalid()
    v = " ".join(v.split())
    if len(v) > TEXT_LIMITS[field]:
        raise invalid()
    return v or None


def _day(v) -> date:
    if not isinstance(v, date):
        raise invalid()
    return v


def match_dict(m: Match, today: date | None = None) -> dict:
    return {"id": m.id, "day": m.day.isoformat(), "weekday": m.day.weekday(), "at": m.at, "place": m.place,
            "opponent": m.opponent, "note": m.note, "status": m.status, "reason": m.reason,
            "schedule_id": m.schedule_id, "past": bool(today and m.day < today),
            "paid": m.paid, "received": m.received, "fee": m.fee, "fee_total": m.fee_total}


def schedule_dict(s: MatchSchedule) -> dict:
    return {"id": s.id, "every": s.every, "weekday": s.weekday, "nth": s.nth, "mday": s.mday,
            "anchor": s.anchor.isoformat() if s.anchor else None, "at": s.at, "place": s.place,
            "opponent": s.opponent}


def fill(uow: UnitOfWork, team: Team, today: date, now) -> int:
    """Add the matches each active calendar has in the next 8 weeks and doesn't have yet. A date whose match
    was deleted or cancelled stays as it is, and a day that already has a match gets no second one. Calendars
    with a fixed opponent go first, so on a day two calendars share (every Monday + Axon on the Monday of week 3)
    the match is against that opponent. Idempotent; the caller commits."""
    added = 0
    end = today + timedelta(days=MATCH_FILL_DAYS)
    busy = {m.day for m in uow.matches.between(team.id, today, end)}
    for s in sorted(uow.schedules.of_team(team.id), key=lambda s: (s.opponent is None, s.id or 0)):
        have = {m.day for m in uow.matches.of_schedule(s.id)} | busy
        for d in schedule_dates(s, today, end):
            if d not in have:
                busy.add(d)
                uow.matches.add(Match(team_id=team.id, day=d, at=s.at, place=s.place, opponent=s.opponent,
                                      schedule_id=s.id, created_at=now))
                added += 1
    return added



OVERLAP_DAYS = 366  # how far ahead two calendars are compared for a shared match day


def can_share(a: MatchSchedule, b: MatchSchedule) -> bool:
    """Two calendars may share match days when they start at the same time (or one has no time) and at most
    one of them has a fixed opponent (or both the same one): the shared days are that opponent's matches."""
    same_time = a.at is None or b.at is None or a.at == b.at
    one_opp = not a.opponent or not b.opponent or same(a.opponent) == same(b.opponent)
    return same_time and one_opp


def same_pattern(a: MatchSchedule, b: MatchSchedule) -> bool:
    """Two calendars that give the same days: a new one like this updates the old one instead."""
    if a.every != b.every:
        return False
    if a.every == "weekly":
        return a.weekday == b.weekday
    if a.every == "biweekly":
        return a.weekday == b.weekday and a.anchor and b.anchor and (a.anchor - b.anchor).days % 14 == 0
    if a.mday or b.mday:
        return a.mday == b.mday
    return (a.nth, a.weekday) == (b.nth, b.weekday)


def upcoming(uow: UnitOfWork, team: Team, today: date, limit: int) -> list[Match]:
    """The next `limit` matches still on, with the cancelled ones between them (they don't count)."""
    out, on = [], 0
    for m in uow.matches.from_day(team.id, today, limit * 4 + 20):
        if on >= limit:
            break
        out.append(m)
        on += m.status == "scheduled"
    return out


class MatchUseCases:
    def __init__(self, d: Deps):
        self.d = d

    def _today(self) -> date:
        return self.d.clock.local_now().date()

    def _team(self, uow, team_id: int) -> Team:
        return get_team(uow, team_id)

    def _match(self, uow, team: Team, match_id) -> Match:
        m = uow.matches.get(match_id) if isinstance(match_id, int) else None
        if not m or m.team_id != team.id or m.status == "deleted":
            raise DomainError(404, "not_found")
        return m

    def _fill(self, uow, team: Team) -> None:
        if fill(uow, team, self._today(), self.d.clock.now()):
            uow.commit()

    # ---- reading (anyone who opened the bot) ----

    def show(self, team_id: int, actor: int | None, limit: int = 5) -> dict:
        """The next `limit` matches still on (cancelled ones shown between them), and the calendars."""
        limit = max(1, min(int(limit), 200))
        with self.d.uow() as uow:
            team = self._team(uow, team_id)
            self._fill(uow, team)
            today = self._today()
            items = upcoming(uow, team, today, limit)
            more = len(upcoming(uow, team, today, limit + 1)) > len(items)
            return {"matches": [match_dict(m, today) for m in items], "more": more, "limit": limit,
                    "schedules": [schedule_dict(s) for s in uow.schedules.of_team(team.id)],
                    "can_edit": bool(actor and uow.admins.role_of(team.id, actor))}

    def past(self, team_id: int, actor: int | None, limit: int = 10) -> list[dict]:
        with self.d.uow() as uow:
            team = self._team(uow, team_id)
            today = self._today()
            return [match_dict(m, today) for m in uow.matches.before(team.id, today, max(1, min(int(limit), 100)))]

    def get(self, team_id: int, actor: int, match_id: int) -> dict:
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            m = self._match(uow, team, match_id)
            out = match_dict(m, self._today())
            key = same(m.opponent)
            c = next((c for c in uow.contacts.of_team(team.id) if key and same(c.name) == key), None)
            out["contact_id"] = c.id if c else None
            out["contact_phone"] = c.phone if c else None
            out["players"] = self._players(uow, m)
            return out

    @staticmethod
    def _players(uow: UnitOfWork, m: Match) -> list[dict]:
        """Who was charged for this match, what, and whether they've paid."""
        bills = [b for b in uow.bills.of_match(m.id) if b.status != "waived"]
        names = {x.id: x.name for x in uow.members.of_team(m.team_id, include_left=True)}
        return sorted(({"member_id": b.member_id, "name": names.get(b.member_id, "?"), "amount": b.amount,
                        "paid": b.status == "paid"} for b in bills), key=lambda r: r["name"].casefold())

    @staticmethod
    def _amount(v, top: int = MAX_FEE) -> int:
        if not isinstance(v, int) or isinstance(v, bool) or not 1000 <= v <= top or v % 1000:
            raise DomainError(400, "match_fee_amount")
        return v

    @staticmethod
    def _bills(uow: UnitOfWork, m: Match) -> list[Bill]:
        return [b for b in uow.bills.of_match(m.id) if b.status != "waived"]

    def _reprice(self, uow: UnitOfWork, m: Match) -> None:
        """Split mode: everyone's share of the total, again (who already paid keeps what they paid)."""
        bills = self._bills(uow, m)
        if not m.fee_total or not bills:
            return
        m.fee = split_share(m.fee_total, len(bills))
        for b in bills:
            if b.status == "unpaid":
                b.amount = m.fee

    @staticmethod
    def _drop(uow: UnitOfWork, team: Team, b: Bill) -> None:
        b.status = "waived"
        for lb in uow.bills.late_of_team(team.id):
            if lb.monthly_key == f"late:{b.id}" and lb.status == "unpaid":
                lb.status = "waived"

    @staticmethod
    def _title(m: Match) -> str:
        return (f"Trận {m.day:%d/%m}" + (f" vs {m.opponent}" if m.opponent else ""))[:100]

    def _fee_result(self, uow, m: Match, **extra) -> dict:
        return {"match": {**match_dict(m, self._today()), "players": self._players(uow, m)}, "title": self._title(m),
                "amount": m.fee, "total": m.fee_total, **extra}

    @staticmethod
    def _ids(member_ids) -> list[int]:
        if not isinstance(member_ids, list) or not all(isinstance(i, int) and not isinstance(i, bool) for i in member_ids):
            raise invalid()
        return list(dict.fromkeys(member_ids))

    def charge_players(self, team_id: int, actor: int, match_id: int, amount, member_ids: list,
                       total: int | None = None) -> dict:
        """People who play (or played) this match pay `amount` each for it, a bill titled after the match
        ("Trận 20/11 vs FC X") in the match's month; or, with `total`, that total split evenly among everyone
        charged for it. Anyone already charged for it is skipped. The amount is kept on the match as the next
        default. Undo takes the bills back."""
        if total is not None:
            total, amount = self._amount(total), 1000
        else:
            amount = self._amount(amount)
        ids = self._ids(member_ids)
        if not ids:
            raise invalid()
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            m = self._match(uow, team, match_id)
            uow.matches.lock(m.id)  # two managers charging at once: the second sees the first one's bills
            already = {b.member_id for b in self._bills(uow, m)}
            chosen = [x for x in uow.members.of_team(team.id, ids=ids) if x.id not in already]
            title, now = self._title(m), self.d.clock.now()
            for x in chosen:
                uow.bills.add(Bill(team_id=team.id, member_id=x.id, kind="charge", title=title,
                                   period=f"{m.day:%Y-%m}", amount=amount, match_id=m.id, created_at=now))
            uow.flush()
            m.fee_total, m.fee = total, amount
            self._reprice(uow, m)
            names = sorted((x.name for x in chosen), key=str.casefold)
            audit(uow, self.d.clock, team.id, actor, "match.fee", target=title,
                  after={"amount": m.fee, "total": total, "members": names})
            uow.commit()
            return self._fee_result(uow, m, charged=names, skipped=len(ids) - len(chosen))

    def set_players(self, team_id: int, actor: int, match_id: int, member_ids: list) -> dict:
        """Who plays, again: people ticked who weren't charged get a bill; people unticked who haven't paid
        have theirs dropped; who already paid stays whatever the list says. In split mode the shares follow."""
        ids = set(self._ids(member_ids))
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            m = self._match(uow, team, match_id)
            uow.matches.lock(m.id)
            if not m.fee:
                raise DomainError(400, "match_no_fee")
            bills = self._bills(uow, m)
            have = {b.member_id for b in bills}
            gone = [b for b in bills if b.status == "unpaid" and b.member_id not in ids]
            new = [x for x in uow.members.of_team(team.id, ids=sorted(ids - have))]
            before = m.fee
            for b in gone:
                self._drop(uow, team, b)
            title, now = self._title(m), self.d.clock.now()
            for x in new:
                uow.bills.add(Bill(team_id=team.id, member_id=x.id, kind="charge", title=title,
                                   period=f"{m.day:%Y-%m}", amount=m.fee, match_id=m.id, created_at=now))
            uow.flush()
            self._reprice(uow, m)
            names = uow.members.names
            added = sorted(names({x.id for x in new}), key=str.casefold)
            removed = sorted(names({b.member_id for b in gone}), key=str.casefold)
            audit(uow, self.d.clock, team.id, actor, "match.players", target=title,
                  after={"added": added, "removed": removed, "amount": m.fee})
            uow.commit()
            return self._fee_result(uow, m, added=added, removed=removed, changed=m.fee != before)

    def set_fee(self, team_id: int, actor: int, match_id: int, amount: int | None = None,
                total: int | None = None) -> dict:
        """A new fee for everyone who hasn't paid yet: `amount` each, or `total` split evenly among all the
        players (who already paid keeps what they paid)."""
        if (amount is None) == (total is None):
            raise invalid()
        amount = self._amount(amount) if amount is not None else None
        total = self._amount(total) if total is not None else None
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            m = self._match(uow, team, match_id)
            uow.matches.lock(m.id)
            bills = self._bills(uow, m)
            if not bills:
                raise DomainError(400, "match_no_fee")
            before = m.fee
            m.fee_total = total
            if amount is not None:
                m.fee = amount
                for b in bills:
                    if b.status == "unpaid":
                        b.amount = amount
            self._reprice(uow, m)
            audit(uow, self.d.clock, team.id, actor, "match.fee_amount", target=self._title(m),
                  before={"amount": before}, after={"amount": m.fee, "total": total})
            uow.commit()
            return self._fee_result(uow, m, changed=m.fee != before,
                                    owing=sorted(uow.members.names({b.member_id for b in bills if b.status == "unpaid"}),
                                                 key=str.casefold))

    def clear_fee(self, team_id: int, actor: int, match_id: int) -> dict:
        """No fee for this match after all: every unpaid bill for it goes (paid ones stay paid)."""
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            m = self._match(uow, team, match_id)
            uow.matches.lock(m.id)
            gone = [b for b in self._bills(uow, m) if b.status == "unpaid"]
            for b in gone:
                self._drop(uow, team, b)
            removed = sorted(uow.members.names({b.member_id for b in gone}), key=str.casefold)
            audit(uow, self.d.clock, team.id, actor, "match.fee_clear", target=self._title(m), after={"removed": removed})
            uow.commit()
            return self._fee_result(uow, m, removed=removed)

    def suggest_days(self, team_id: int, actor: int, n: int = 4) -> list[str]:
        """Days to offer when adding a match: the calendars' next free days, else the next weekend days."""
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            today = self._today()
            taken = {m.day for m in uow.matches.between(team.id, today, today + timedelta(days=120))}
            days = sorted({d for s in uow.schedules.of_team(team.id)
                           for d in schedule_dates(s, today, today + timedelta(days=120)) if d not in taken})
            if not days:
                days = [today + timedelta(days=i) for i in range(60) if (today + timedelta(days=i)).weekday() >= 5]
            return [d.isoformat() for d in days[:n]]

    def defaults(self, team_id: int, actor: int) -> dict:
        """The usual time and pitch: the first calendar's."""
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            s = next(iter(uow.schedules.of_team(team.id)), None)
            return {"at": s.at, "place": s.place} if s else {"at": None, "place": None}

    # ---- changing (managers) ----

    def add(self, team_id: int, actor: int, items: list) -> list[dict]:
        """Add matches: each {day, at?, place?, opponent?, note?}."""
        if not isinstance(items, list) or not 1 <= len(items) <= MAX_MATCHES_AT_ONCE:
            raise invalid()
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            made = []
            for it in items:
                if not isinstance(it, dict):
                    raise invalid()
                m = Match(team_id=team.id, day=_day(it.get("day")), at=_time(it.get("at")),
                          place=_text("place", it.get("place")), opponent=_text("opponent", it.get("opponent")),
                          note=_text("note", it.get("note")), created_at=self.d.clock.now())
                uow.matches.add(m)
                made.append(m)
            uow.flush()
            first = made[0]
            audit(uow, self.d.clock, team.id, actor, "match.add",
                  target=(f"{first.day:%d/%m} {first.opponent or ''}".strip() if len(made) == 1 else f"{len(made)}"),
                  after={"count": len(made)})
            uow.commit()
            return [match_dict(m, self._today()) for m in made]

    def update(self, team_id: int, actor: int, match_id: int, changes: dict) -> dict:
        """Change some of day, at, place, opponent, note (None clears all but the day)."""
        if not isinstance(changes, dict) or not changes or not set(changes) <= {"day", "at", "place", "opponent", "note"}:
            raise invalid()
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            m = self._match(uow, team, match_id)
            clean = {k: (_day(v) if k == "day" else _time(v) if k == "at" else _text(k, v)) for k, v in changes.items()}
            before = {k: getattr(m, k) for k in clean}
            for k, v in clean.items():
                setattr(m, k, v)
            audit(uow, self.d.clock, team.id, actor, "match.update", target=f"{m.day:%d/%m} {m.opponent or ''}".strip(),
                  before={k: (v.isoformat() if isinstance(v, date) else v) for k, v in before.items()},
                  after={k: (v.isoformat() if isinstance(v, date) else v) for k, v in clean.items()})
            uow.commit()
            return match_dict(m, self._today())

    def delete(self, team_id: int, actor: int, match_id: int) -> dict:
        """Gone from the calendar (a calendar won't bring the date back)."""
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            m = self._match(uow, team, match_id)
            m.status = "deleted"
            audit(uow, self.d.clock, team.id, actor, "match.delete", target=f"{m.day:%d/%m} {m.opponent or ''}".strip())
            uow.commit()
            return match_dict(m, self._today())

    def cancel(self, team_id: int, actor: int, match_id: int, reason: str | None = None) -> dict:
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            m = self._match(uow, team, match_id)
            if m.status == "cancelled":
                raise DomainError(409, "already_resolved")
            m.status, m.reason = "cancelled", _text("reason", reason)
            audit(uow, self.d.clock, team.id, actor, "match.cancel", target=f"{m.day:%d/%m} {m.opponent or ''}".strip(),
                  after={"reason": m.reason})
            uow.commit()
            return match_dict(m, self._today())

    def restore(self, team_id: int, actor: int, match_id: int) -> dict:
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            m = self._match(uow, team, match_id)
            if m.status != "cancelled":
                raise DomainError(409, "already_resolved")
            m.status, m.reason = "scheduled", None
            audit(uow, self.d.clock, team.id, actor, "match.restore", target=f"{m.day:%d/%m} {m.opponent or ''}".strip())
            uow.commit()
            return match_dict(m, self._today())

    def cancel_on(self, team_id: int, actor: int, day: date, reason: str | None = None) -> dict:
        """Cancel the one match still on that day (for `/matches cancel 30/11 rain`)."""
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            ids = [m.id for m in uow.matches.between(team.id, _day(day), day, statuses=("scheduled",))]
        if len(ids) != 1:
            raise DomainError(404 if not ids else 409, "match_not_found" if not ids else "match_ambiguous")
        return self.cancel(team_id, actor, ids[0], reason)

    def add_schedule(self, team_id: int, actor: int, every: str, weekday: int | None = None, nth: int | None = None,
                     mday: int | None = None, anchor: date | None = None, at: str | None = None,
                     place: str | None = None, opponent: str | None = None) -> dict:
        """A repeating calendar, optionally against one opponent (Axon every Monday of week 1); its matches
        for the next 8 weeks appear at once. One with the same days as a calendar we have updates that calendar
        instead (time, pitch, opponent given); one that shares any match day with another calendar in the next
        year is refused (schedule_overlap, with that calendar and the first shared days). Days that already
        have a match are skipped and counted."""
        ok = every in EVERY and (
            (every == "weekly" and weekday in range(7)) or
            (every == "biweekly" and isinstance(anchor, date)) or
            (every == "monthly" and ((isinstance(mday, int) and 1 <= mday <= 31) or
                                     (weekday in range(7) and nth in (1, 2, 3, 4, -1)))))
        if not ok:
            raise invalid()
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            new = MatchSchedule(team_id=team.id, every=every, weekday=weekday if every != "biweekly" else anchor.weekday(),
                                nth=nth if every == "monthly" and not mday else None,
                                mday=mday if every == "monthly" else None,
                                anchor=anchor if every == "biweekly" else None, at=_time(at),
                                place=_text("place", place), opponent=_text("opponent", opponent),
                                created_at=self.d.clock.now())
            today = self._today()
            have = uow.schedules.of_team(team.id)
            # the same days as a calendar we already have: update that one (what was given replaces its values)
            old = next((x for x in have if same_pattern(x, new)), None)
            if old:
                clean = {k: getattr(new, k) for k in ("at", "place", "opponent") if getattr(new, k) is not None}
                before = {k: getattr(old, k) for k in clean}
                moved = self._apply(uow, old, clean)
                audit(uow, self.d.clock, team.id, actor, "schedule.update", target=old.opponent or old.every,
                      before=before, after={**clean, "matches": moved})
                uow.commit()
                return {**schedule_dict(old), "updated": True, "moved": moved, "skipped": 0}
            # sharing match days with another calendar: fine at the same time with one fixed opponent between
            # them (that opponent gets the shared days), refused otherwise, with the first shared days
            end = today + timedelta(days=OVERLAP_DAYS)
            mine = set(schedule_dates(new, today, end))
            shared = []
            for x in have:
                both = sorted(mine & set(schedule_dates(x, today, end)))
                if not both:
                    continue
                if not can_share(new, x):
                    raise DomainError(409, "schedule_overlap", schedule=schedule_dict(x),
                                      days=[d.isoformat() for d in both[:3]], count=len(both),
                                      why="time" if new.at and x.at and new.at != x.at else "opponent")
                shared.append((x, both))
            if len(have) >= MAX_SCHEDULES:
                raise DomainError(400, "too_many_schedules")
            uow.schedules.add(new)
            uow.flush()
            # the shared days the other calendar already filled: the new calendar's opponent takes them over
            fill_end = today + timedelta(days=MATCH_FILL_DAYS)
            took = 0
            for x, both in shared:
                if new.opponent and not x.opponent:
                    days = set(both)
                    for m in uow.matches.of_schedule(x.id):
                        if m.day in days and m.status == "scheduled" and not m.opponent and not m.note \
                                and m.at == x.at and m.place == x.place:
                            m.schedule_id, m.opponent = new.id, new.opponent
                            m.at, m.place = new.at or m.at, new.place or m.place
                            took += 1
            uow.flush()
            fill(uow, team, today, self.d.clock.now())
            uow.flush()
            ours = {m.day for m in uow.matches.of_schedule(new.id)}
            theirs = {d for x, both in shared if x.opponent and not new.opponent for d in both}
            skipped = [d.isoformat() for d in schedule_dates(new, today, fill_end) if d not in ours and d not in theirs]
            audit(uow, self.d.clock, team.id, actor, "schedule.add", target=new.opponent or every,
                  after={**schedule_dict(new), "took": took})
            uow.commit()
            return {**schedule_dict(new), "updated": False, "skipped": len(skipped), "skipped_days": skipped,
                    "took": took, "shared": [{"schedule": schedule_dict(x), "count": len(both),
                                              "ours": bool(new.opponent and not x.opponent)} for x, both in shared]}

    def _schedule(self, uow, team: Team, schedule_id) -> MatchSchedule:
        s = uow.schedules.get(schedule_id) if isinstance(schedule_id, int) and not isinstance(schedule_id, bool) else None
        if not s or s.team_id != team.id or not s.active:
            raise DomainError(404, "not_found")
        return s

    def get_schedule(self, team_id: int, actor: int, schedule_id: int) -> dict:
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            s = self._schedule(uow, team, schedule_id)
            today = self._today()
            nxt = [m for m in uow.matches.of_schedule(s.id) if m.day >= today and m.status == "scheduled"]
            return {**schedule_dict(s), "next": [match_dict(m, today) for m in sorted(nxt, key=lambda m: m.day)[:4]]}

    def schedules_with(self, team_id: int, actor: int, opponent: str) -> list[dict]:
        """The calendars against this opponent (name compared like contacts: accents, case, spaces ignored)."""
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            key = same(opponent)
            return [schedule_dict(s) for s in uow.schedules.of_team(team.id) if key and same(s.opponent) == key]

    def _apply(self, uow, s: MatchSchedule, clean: dict) -> int:
        """Set a calendar's values; its matches still ahead that still have the old value follow.
        Returns how many matches changed."""
        today, moved = self._today(), 0
        for m in uow.matches.of_schedule(s.id):
            if m.day < today or m.status != "scheduled":
                continue
            hit = False
            for k, v in clean.items():
                if getattr(m, k) == getattr(s, k) and getattr(s, k) != v:
                    setattr(m, k, v)
                    hit = True
            moved += hit
        for k, v in clean.items():
            setattr(s, k, v)
        return moved

    def update_schedule(self, team_id: int, actor: int, schedule_id: int, changes: dict) -> dict:
        """Change a calendar's time, pitch or opponent (None clears). Its matches still ahead follow, unless
        that match was changed by hand (it no longer has the calendar's old value). Undoable."""
        if not isinstance(changes, dict) or not changes or not set(changes) <= {"at", "place", "opponent"}:
            raise invalid()
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            s = self._schedule(uow, team, schedule_id)
            clean = {k: (_time(v) if k == "at" else _text(k, v)) for k, v in changes.items()}
            before = {k: getattr(s, k) for k in clean}
            moved = self._apply(uow, s, clean)
            audit(uow, self.d.clock, team.id, actor, "schedule.update", target=s.opponent or s.every,
                  before=before, after={**clean, "matches": moved})
            uow.commit()
            return {**schedule_dict(s), "moved": moved}

    def stop_schedule(self, team_id: int, actor: int, schedule_id: int) -> dict:
        """No more dates from it. Its future dates the calendar made and nobody changed (no opponent, or the
        calendar's own opponent; no note) go; the others stay."""
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            s = self._schedule(uow, team, schedule_id)
            s.active = False
            today, dropped = self._today(), 0
            for m in uow.matches.of_schedule(s.id):
                if m.day >= today and m.status == "scheduled" and m.opponent == s.opponent and not m.note:
                    uow.matches.remove(m)
                    dropped += 1
            audit(uow, self.d.clock, team.id, actor, "schedule.stop", target=s.every, after={"dropped": dropped})
            uow.commit()
            return {**schedule_dict(s), "dropped": dropped}

    def record_money(self, team_id: int, actor: int, match_id: int, kind: str, amount: int,
                     note: str | None = None) -> dict:
        """Money for a match: "paid" (spending: an expense) or "received" (income), titled after the match and
        the note ("Trận 07/12 vs FC Moreh: tiền sân"), dated on the match day (today for a match still ahead,
        e.g. a deposit), and added up on the match. Undo takes both back."""
        from .money import MoneyUseCases
        if kind not in ("paid", "received"):
            raise invalid()
        mu = MoneyUseCases(self.d)
        with self.d.uow() as uow:
            team = manager_team(uow, team_id, actor)
            m = self._match(uow, team, match_id)
            base = f"Trận {m.day:%d/%m}" + (f" vs {m.opponent}" if m.opponent else "")
            note = " ".join((note or "").split())
            title = mu._check(amount, f"{base}: {note}" if note else base, 200)
            today = self._today()
            at = mu._when(min(m.day, today))
            if kind == "paid":
                uow.expenses.add(Expense(team_id=team.id, amount=amount, title=title, created_by=actor, created_at=at))
                m.paid = (m.paid or 0) + amount
            else:
                uow.payments.add(Payment(team_id=team.id, source="other", amount=amount, status="matched",
                                         recorded_by=actor, note=title, created_at=at))
                m.received = (m.received or 0) + amount
            audit(uow, self.d.clock, team.id, actor, "match.money", target=title, after={"kind": kind, "amount": amount})
            uow.commit()
            return {"match": match_dict(m, self._today()), "kind": kind, "amount": amount, "title": title,
                    "by": display_name(uow, actor), "at": self.d.clock.fmt(at), "backdated": m.day < today,
                    "balance": billing.fund(uow, team)["balance"]}

    # ---- the clock ----

    def due_reminders(self, team: Team, uow: UnitOfWork) -> dict:
        """For the job: tomorrow's matches (followers) and matches in 7 days without an opponent (managers)."""
        today = self._today()
        tomorrow = uow.matches.between(team.id, today + timedelta(days=1), today + timedelta(days=1), ("scheduled",))
        week = [m for m in uow.matches.between(team.id, today + timedelta(days=7), today + timedelta(days=7),
                                               ("scheduled",)) if not m.opponent]
        return {"tomorrow": [match_dict(m, today) for m in tomorrow], "open": [match_dict(m, today) for m in week]}
