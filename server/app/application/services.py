"""All use cases, grouped. The controllers (bots, webhooks, scheduler) talk to this and nothing deeper."""
from dataclasses import dataclass

from .contacts import ContactUseCases
from .duties import DutyUseCases
from .jobs import JobUseCases
from .matches import MatchUseCases
from .members import MemberUseCases
from .money import MoneyUseCases
from .ops import OpsUseCases
from .plans import PlanUseCases
from .ports import Deps
from .registration import RegistrationUseCases
from .teams import TeamUseCases
from .undo import UndoUseCases
from .users import UserUseCases
from .web import WebUseCases


@dataclass(frozen=True)
class Services:
    users: UserUseCases
    registration: RegistrationUseCases
    teams: TeamUseCases
    members: MemberUseCases
    money: MoneyUseCases
    plans: PlanUseCases
    jobs: JobUseCases
    web: WebUseCases
    undo: UndoUseCases
    matches: MatchUseCases
    contacts: ContactUseCases
    ops: OpsUseCases
    duties: DutyUseCases


def build_services(d: Deps) -> Services:
    return Services(users=UserUseCases(d), registration=RegistrationUseCases(d), teams=TeamUseCases(d),
                    members=MemberUseCases(d), money=MoneyUseCases(d), plans=PlanUseCases(d), jobs=JobUseCases(d),
                    web=WebUseCases(d), undo=UndoUseCases(d),
                    matches=MatchUseCases(d), contacts=ContactUseCases(d), ops=OpsUseCases(d),
                    duties=DutyUseCases(d))
