"""Database tables, mapped onto the domain dataclasses (SQLAlchemy imperative mapping).

The domain stays free of SQLAlchemy: this module knows about the domain, never the other way round."""
from sqlalchemy import (JSON, BigInteger, Boolean, Column, Date, DateTime, ForeignKey, Integer, MetaData, String, Table,
                        Text, UniqueConstraint)
from sqlalchemy.orm import registry

from ..domain import entities as e

metadata = MetaData()
mapper_registry = registry(metadata=metadata)


def _id():
    return Column("id", Integer, primary_key=True)


users = Table(
    "tg_users", metadata,
    Column("tg_id", BigInteger, primary_key=True, autoincrement=False),
    Column("first_name", String(128)), Column("last_name", String(128)), Column("username", String(64)),
    Column("lang", String(2)), Column("updated_at", DateTime),
)

team_requests = Table(
    "team_requests", metadata, _id(),
    Column("tg_id", BigInteger, index=True, nullable=False), Column("team_name", String(100), nullable=False),
    Column("status", String(16), nullable=False), Column("decided_by", BigInteger),
    Column("created_at", DateTime, nullable=False), Column("decided_at", DateTime),
)

teams = Table(
    "teams", metadata, _id(),
    Column("name", String(100), nullable=False), Column("bot_id", BigInteger, unique=True, nullable=False),
    Column("bot_username", String(64), nullable=False), Column("bot_token_enc", Text, nullable=False),
    Column("webhook_secret", String(64), nullable=False), Column("owner_tg_id", BigInteger, index=True, nullable=False),
    Column("group_chat_id", BigInteger), Column("fee", Integer, nullable=False), Column("due_day", Integer, nullable=False),
    Column("lang", String(2), nullable=False), Column("bank_name", String(64)), Column("bank_account", String(32)),
    Column("bank_holder", String(128)), Column("sepay_key_hash", String(64)), Column("last_billed_period", String(7)),
    Column("sepay_token_enc", Text), Column("sepay_webhook_id", String(64)),
    Column("public_token", String(32), unique=True), Column("pay_account", String(32)),
    Column("notify_day", Integer), Column("due_days", Integer), Column("late_fee", Integer),
    Column("late_fee_since", Date), Column("fee_months", Integer),
    Column("sepay_quota", Integer), Column("sepay_cycle_day", Integer),
    Column("rules", Text), Column("rules_updated_at", DateTime),
    Column("charge_due_days", Integer), Column("charge_late_fee", Integer), Column("charge_late_since", Date),
    Column("active", Boolean, nullable=False), Column("created_at", DateTime, nullable=False),
)

team_admins = Table(
    "team_admins", metadata, _id(),
    Column("team_id", ForeignKey("teams.id"), index=True, nullable=False), Column("tg_id", BigInteger, nullable=False),
    Column("role", String(16), nullable=False), Column("added_by", BigInteger), Column("added_at", DateTime),
    UniqueConstraint("team_id", "tg_id"),
)

manager_requests = Table(
    "manager_requests", metadata, _id(),
    Column("team_id", ForeignKey("teams.id"), index=True, nullable=False), Column("tg_id", BigInteger, nullable=False),
    Column("status", String(16), nullable=False), Column("created_at", DateTime, nullable=False),
    Column("decided_at", DateTime),
)

followers = Table(
    "team_followers", metadata, _id(),
    Column("team_id", ForeignKey("teams.id"), index=True, nullable=False), Column("tg_id", BigInteger, nullable=False),
    Column("muted", Boolean, nullable=False), Column("created_at", DateTime, nullable=False),
    UniqueConstraint("team_id", "tg_id"),
)

members = Table(
    "members", metadata, _id(),
    Column("team_id", ForeignKey("teams.id"), index=True, nullable=False), Column("name", String(100), nullable=False),
    Column("nickname", String(64)), Column("shirt_number", String(8)), Column("phone", String(32)),
    Column("note", String(255)), Column("fee_override", Integer), Column("status", String(16), nullable=False),
    Column("created_at", DateTime, nullable=False), Column("plan_id", Integer),
    Column("plan_from", String(7)), Column("plan_until", String(7)),
)

plan_members = Table(
    "plan_members", metadata, _id(),
    Column("team_id", ForeignKey("teams.id"), index=True, nullable=False),
    Column("plan_id", ForeignKey("fee_plans.id"), index=True, nullable=False),
    Column("member_id", ForeignKey("members.id"), index=True, nullable=False),
    Column("start", String(7)), Column("until", String(7)), Column("created_at", DateTime, nullable=False),
)

fee_plans = Table(
    "fee_plans", metadata, _id(),
    Column("team_id", ForeignKey("teams.id"), index=True, nullable=False), Column("amount", Integer, nullable=False),
    Column("months", Integer, nullable=False), Column("created_at", DateTime, nullable=False),
    Column("notify_day", Integer), Column("due_days", Integer), Column("late_fee", Integer),
    Column("late_fee_since", Date),
)

payments = Table(
    "payments", metadata, _id(),
    Column("team_id", ForeignKey("teams.id"), index=True, nullable=False), Column("source", String(16), nullable=False),
    Column("amount", Integer, nullable=False), Column("sepay_tx_id", String(64), unique=True),
    Column("content", String(500)), Column("intent_id", Integer), Column("payer_tg_id", BigInteger),
    Column("recorded_by", BigInteger), Column("status", String(16), nullable=False), Column("reason", String(32)),
    Column("note", String(500)), Column("created_at", DateTime, nullable=False),
)

bills = Table(
    "bills", metadata, _id(),
    Column("team_id", ForeignKey("teams.id"), index=True, nullable=False),
    Column("member_id", ForeignKey("members.id"), index=True, nullable=False),
    Column("kind", String(16), nullable=False), Column("title", String(100), nullable=False),
    Column("period", String(7), nullable=False), Column("amount", Integer, nullable=False),
    Column("status", String(16), nullable=False), Column("monthly_key", String(32), unique=True),
    Column("payment_id", ForeignKey("payments.id")), Column("created_at", DateTime, nullable=False),
    Column("paid_at", DateTime), Column("months", Integer), Column("plan_id", Integer),
    Column("due_on", Date), Column("match_id", Integer, index=True),
)

payment_intents = Table(
    "payment_intents", metadata, _id(),
    Column("team_id", ForeignKey("teams.id"), index=True, nullable=False), Column("code", String(16), unique=True),
    Column("amount", Integer, nullable=False), Column("payer_tg_id", BigInteger), Column("bill_ids", JSON),
    Column("member_names", JSON), Column("status", String(16), nullable=False), Column("payment_id", Integer),
    Column("kind", String(16)), Column("note", String(200)),
    Column("created_at", DateTime, nullable=False), Column("expires_at", DateTime, nullable=False),
)

expenses = Table(
    "expenses", metadata, _id(),
    Column("team_id", ForeignKey("teams.id"), index=True, nullable=False), Column("amount", Integer, nullable=False),
    Column("title", String(200), nullable=False), Column("photo_file_id", String(255)),
    Column("created_by", BigInteger, nullable=False), Column("created_at", DateTime, nullable=False),
)

audit_log = Table(
    "audit_log", metadata, _id(),
    Column("team_id", Integer, index=True), Column("actor_tg_id", BigInteger), Column("action", String(64), nullable=False),
    Column("target", String(200)), Column("before", JSON), Column("after", JSON), Column("created_at", DateTime),
    Column("undo", JSON(none_as_null=True)), Column("undone_at", DateTime), Column("undone_by", BigInteger),
)

# Infrastructure-only secrets (e.g. the admin's Telegram login for @BotFather), encrypted. Not a domain thing,
# so not mapped onto an entity.
app_secrets = Table(
    "app_secrets", metadata,
    Column("name", String(64), primary_key=True), Column("value_enc", Text, nullable=False),
    Column("updated_at", DateTime),
)

job_runs = Table(
    "job_log", metadata,
    Column("key", String(100), primary_key=True), Column("created_at", DateTime),
)

matches = Table(
    "matches", metadata, _id(),
    Column("team_id", ForeignKey("teams.id"), index=True, nullable=False), Column("day", Date, nullable=False),
    Column("at", String(5)), Column("place", String(100)), Column("opponent", String(100)), Column("note", String(255)),
    Column("status", String(16), nullable=False), Column("reason", String(255)), Column("schedule_id", Integer),
    Column("created_at", DateTime, nullable=False), Column("paid", Integer), Column("received", Integer), Column("fee", Integer), Column("fee_total", Integer),
)

match_schedules = Table(
    "match_schedules", metadata, _id(),
    Column("team_id", ForeignKey("teams.id"), index=True, nullable=False), Column("every", String(16), nullable=False),
    Column("weekday", Integer), Column("nth", Integer), Column("mday", Integer), Column("anchor", Date),
    Column("at", String(5)), Column("place", String(100)), Column("opponent", String(100)),
    Column("active", Boolean, nullable=False),
    Column("created_at", DateTime, nullable=False),
)

contacts = Table(
    "contacts", metadata, _id(),
    Column("team_id", ForeignKey("teams.id"), index=True, nullable=False), Column("name", String(100), nullable=False),
    Column("phone", String(32)), Column("note", String(500)), Column("created_at", DateTime, nullable=False),
)

duties = Table(
    "duties", metadata, _id(),
    Column("team_id", ForeignKey("teams.id"), index=True, nullable=False), Column("name", String(60), nullable=False),
    Column("every", String(16), nullable=False), Column("weekday", Integer), Column("nth", Integer),
    Column("mday", Integer), Column("anchor", Date), Column("members", JSON), Column("active", Boolean, nullable=False),
    Column("created_at", DateTime, nullable=False), Column("skips", JSON),
)

duty_turns = Table(
    "duty_turns", metadata, _id(),
    Column("team_id", ForeignKey("teams.id"), index=True, nullable=False),
    Column("duty_id", Integer, index=True, nullable=False), Column("day", Date, nullable=False),
    Column("member_id", Integer, nullable=False), Column("rot_member_id", Integer, nullable=False),
    Column("created_at", DateTime, nullable=False),
)

_MAPPINGS = [
    (e.User, users), (e.TeamRequest, team_requests), (e.Team, teams), (e.TeamAdmin, team_admins),
    (e.ManagerRequest, manager_requests), (e.Member, members), (e.FeePlan, fee_plans), (e.PlanMember, plan_members), (e.Follower, followers), (e.Payment, payments), (e.Bill, bills),
    (e.PaymentIntent, payment_intents), (e.Expense, expenses), (e.AuditEntry, audit_log), (e.JobRun, job_runs),
    (e.Match, matches), (e.MatchSchedule, match_schedules), (e.Contact, contacts),
    (e.Duty, duties), (e.DutyTurn, duty_turns),
]
_started = False


def start_mappers() -> None:
    """Map the domain dataclasses onto the tables. Safe to call more than once."""
    global _started
    if _started:
        return
    for cls, table in _MAPPINGS:
        mapper_registry.map_imperatively(cls, table)
    _started = True
