"""Use cases for the team's pay page: what someone without Telegram may see and do.

The page is reached by a secret link (/p/<public_token>/) that managers share. With it, anyone can read what a
member can read in the team bot (/start, /status, /fund, /history, /bank) plus the roster, and get a QR code to
pay for chosen members. Everything else is read-only: managing stays in Telegram. The roster leaves out phone
numbers and notes, and payments are labelled by whom they paid for, never by the raw bank memo (which can carry
the sender's full name and bank references)."""
import re

from ..domain.entities import Team
from .contacts import same
from ..domain.errors import DomainError, invalid
from ..domain.rules import months_between, period_label
from . import billing
from .matches import match_dict
from .ports import Deps, UnitOfWork

MAX_MEMBERS_PER_PAYMENT = 50
MAX_MONTHS = 36  # the page lists months back to the first record, at most this many


def _team(uow: UnitOfWork, token: str) -> Team:
    team = uow.teams.by_public_token(token) if token and len(token) <= 64 else None
    if not team:
        raise DomainError(404, "not_found")
    return team


class WebUseCases:
    def __init__(self, d: Deps):
        self.d = d

    def team_id(self, token: str) -> int:
        """Which team a pay-page link belongs to (404 if none)."""
        with self.d.uow() as uow:
            return _team(uow, token).id

    def page(self, token: str) -> dict:
        """Everything the page shows: the team, its bank account, and who owes what."""
        with self.d.uow() as uow:
            team = _team(uow, token)
            billing.ensure_bills(uow, self.d, team)
            unpaid = [{"member_id": g["member_id"], "name": g["name"], "total": g["total"],
                       "bills": [{"kind": b["kind"], "title": b["title"], "period_label": b["period_label"],
                                  "months": b["months"], "amount": b["amount"], "days": b.get("days"),
                                  "of": b.get("of"), "due": b.get("due")}
                                 for b in g["bills"]]}
                      for g in billing.unpaid_by_member(uow, team)]
            period = self.d.clock.current_period()
            fund = billing.fund(uow, team)
            return {"team": team.name, "lang": team.lang, "period_label": period_label(period),
                    "fee": team.fee,
                    "fees": [{k: v for k, v in g.items() if k not in ("notify", "due_on", "plan_id")}
                             for g in billing.fee_groups(uow, self.d, team)],
                    "has_bank": team.has_bank(),
                    "bank_name": team.bank_name, "bank_account": team.pay_to(), "bank_holder": team.bank_holder,
                    "bot_username": team.bot_username, "unpaid": unpaid,
                    "total_unpaid": sum(u["total"] for u in unpaid),
                    "paid": billing.team_status(uow, self.d, team)["paid"],
                    "fund": {k: fund[k] for k in ("income", "other_income", "expense", "balance")},
                    "months": self._months(uow, team, period),
                    "history": self._history(uow, team, 30),
                    "members": self._members(uow, team, {u["member_id"]: u["total"] for u in unpaid}),
                    "matches": self._matches(uow, team),
                    "contacts": self._contacts(uow, team),
                    "duties": self._duties(uow, team),
                    "rules": team.rules,
                    "rules_updated_at": self.d.clock.fmt(team.rules_updated_at) if team.rules and team.rules_updated_at else None}

    def _duties(self, uow: UnitOfWork, team: Team) -> list[dict]:
        """Each duty: its schedule, its people in turn order and its next dates, for the Duties tab."""
        from .duties import DutyUseCases
        du = DutyUseCases(self.d)
        return [{k: v for k, v in du._view(uow, team, x).items() if k != "id"} for x in du._fill_all(uow, team)]

    def _contacts(self, uow: UnitOfWork, team: Team) -> list[dict]:
        """Opposing teams A–Z with phone, note and their match history (the team chose to show phones here)."""
        from ..domain.rules import fold
        today = self.d.clock.local_now().date()
        ms = uow.matches.all_of_team(team.id)
        out = []
        for c in sorted(uow.contacts.of_team(team.id), key=lambda c: fold(c.name)):
            mine = [m for m in ms if same(m.opponent) == same(c.name)]
            played = [m for m in mine if m.day < today and m.status == "scheduled"]
            ahead = [m for m in mine if m.day >= today and m.status == "scheduled"]
            out.append({"name": c.name, "phone": c.phone, "note": c.note, "played": len(played),
                        "cancelled": sum(m.status == "cancelled" for m in mine),
                        "last": played[-1].day.isoformat() if played else None,
                        "next": ahead[0].day.isoformat() if ahead else None})
        return out

    def _matches(self, uow: UnitOfWork, team: Team) -> list[dict]:
        """The next 10 matches still on (and cancelled ones between them), for the Calendar tab."""
        from .matches import fill, upcoming
        today = self.d.clock.local_now().date()
        if fill(uow, team, today, self.d.clock.now()):
            uow.commit()
        return [{k: m[k] for k in ("day", "weekday", "at", "place", "opponent", "note", "status", "reason")}
                for m in (match_dict(x) for x in upcoming(uow, team, today, 10))]

    def _months(self, uow: UnitOfWork, team: Team, period: str) -> list[dict]:
        """Money in and out per month, newest first, from the month of the first record (backdated ones
        included) to this month."""
        firsts = [x for x in (uow.payments.first_at(team.id), uow.expenses.first_at(team.id)) if x]
        start = self.d.clock.fmt(min(firsts)) if firsts else None  # "dd/mm/yyyy HH:MM", local time
        first = f"{start[6:10]}-{start[3:5]}" if start else period
        n = max(1, min(MAX_MONTHS, months_between(first, period) + 1))
        y, m = map(int, period.split("-"))
        periods = []
        for _ in range(n):
            periods.append(f"{y:04d}-{m:02d}")
            y, m = (y - 1, 12) if m == 1 else (y, m - 1)
        bounds = [self.d.clock.month_bounds(p) for p in periods]  # newest first
        since, until = bounds[-1][0], bounds[0][1]
        totals = {p: {"collected": 0, "spent": 0} for p in periods}

        def add(rows, key):  # each row into the month whose bounds hold it (two queries, not two per month)
            for at, amount in rows:
                for p, (start, end) in zip(periods, bounds):
                    if start <= at < end:
                        totals[p][key] += amount
                        break
        add(uow.payments.amounts_between(team.id, since, until), "collected")
        add(uow.expenses.amounts_between(team.id, since, until), "spent")
        return [{"period": p, "period_label": period_label(p), **totals[p]} for p in periods]

    def month(self, token: str, period: str) -> dict:
        """Every transaction of one month ("YYYY-MM"), newest first, with the month's totals."""
        if not isinstance(period, str) or not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", period):
            raise invalid()
        with self.d.uow() as uow:
            team = _team(uow, token)
            start, end = self.d.clock.month_bounds(period)
            items = self._items(uow, uow.payments.between(team.id, start, end),
                                uow.expenses.between(team.id, start, end))
            return {"period": period, "period_label": period_label(period),
                    **billing.month_totals(uow, self.d, team, period), "items": items}

    def _history(self, uow: UnitOfWork, team: Team, limit: int) -> list[dict]:
        return self._items(uow, uow.payments.latest(team.id, limit), uow.expenses.latest(team.id, limit))[:limit]

    def _items(self, uow: UnitOfWork, payments: list, expenses: list) -> list[dict]:
        """Payments and expenses as one list, newest first. Payments are labelled by whom they paid for
        (or the manager's note), never by the bank memo."""
        names = uow.intents.members_of([p.intent_id for p in payments if p.intent_id])
        items = []
        for p in payments:
            who = names.get(p.intent_id) if p.intent_id and p.source != "donation" else None  # a donation: its note, with the reason
            label = ", ".join(who) if who else (p.note if p.status != "unmatched" else None)
            items.append({"type": "in", "amount": p.amount, "kind": "unassigned" if label is None else p.source,
                          "title": label or "", "ts": p.created_at})
        items += [{"type": "out", "amount": e.amount, "kind": "expense", "title": e.title, "ts": e.created_at}
                  for e in expenses]
        items.sort(key=lambda i: i["ts"], reverse=True)
        return [{k: v for k, v in i.items() if k != "ts"} | {"at": self.d.clock.fmt(i["ts"])} for i in items]

    def _members(self, uow: UnitOfWork, team: Team, owes: dict[int, int]) -> list[dict]:
        """The roster (members who haven't left), without phone numbers or notes. `owes`: member id -> unpaid
        total, from the same unpaid list the page shows (active and paused members, like this roster)."""
        members = sorted(uow.members.of_team(team.id), key=lambda m: m.name.casefold())
        plans = billing.plans_of(uow, team)
        out = []
        for m in members:
            fee, months = billing.fee_of(team, m, plans, self.d.clock.current_period())
            out.append({"id": m.id, "name": m.name, "nickname": m.nickname, "shirt_number": m.shirt_number, "status": m.status,
                        "fee": fee, "months": months,
                        "owes": owes.get(m.id, 0)})
        return out

    def create_intent(self, token: str, member_ids: list) -> dict:
        """A QR code for the chosen members' unpaid bills. No Telegram payer, so no private receipt;
        the team group still gets the "paid" post."""
        if (not isinstance(member_ids, list) or not 1 <= len(member_ids) <= MAX_MEMBERS_PER_PAYMENT
                or not all(isinstance(i, int) and not isinstance(i, bool) for i in member_ids)):
            raise invalid()
        with self.d.uow() as uow:
            team = _team(uow, token)
            r = billing.create_intent(uow, self.d, team, list(dict.fromkeys(member_ids)), None)
            return {k: r[k] for k in ("code", "content", "amount", "qr_url", "bank_name", "bank_account",
                                      "bank_holder", "members", "expires_at")}

    def donate(self, token: str, amount, name, reason=None) -> dict:
        """A donation QR from the pay page: any multiple of 1.000đ, an optional name and reason."""
        if any(v is not None and not isinstance(v, str) for v in (name, reason)):
            raise invalid()
        with self.d.uow() as uow:
            r = billing.create_donation(uow, self.d, _team(uow, token), amount, name, None, reason)
            return {k: r[k] for k in ("code", "content", "amount", "qr_url", "bank_name", "bank_account",
                                      "bank_holder", "members", "reason", "expires_at", "donation")}

    def intent_status(self, token: str, code: str) -> dict:
        """pending | paid | expired, for the page to poll while the payer transfers."""
        with self.d.uow() as uow:
            team = _team(uow, token)
            intent = uow.intents.find_by_codes(team.id, [code]) if code and len(code) <= 16 else None
            if not intent:
                raise DomainError(404, "not_found")
            status = intent.status
            if status == "pending" and intent.expires_at and intent.expires_at < self.d.clock.now():
                status = "expired"
            return {"code": intent.code, "status": status, "amount": intent.amount, "members": intent.member_names,
                    "donation": intent.kind == "donation"}
