"""The CRM's figures of a year (lot 3, ADR-060). Amounts in cents, HT."""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel


class FiguresOut(BaseModel):
    revenue_ht_cents: int  # invoices and credit notes issued in the year
    cost_cents: int | None  # hours clocked and products used; None: a cost is missing
    costs_missing: bool
    margin_bp: int | None  # only with hours clocked
    collected_cents: int  # payments received in the year (TTC)


class MonthOut(BaseModel):
    month: int  # 1…12
    contracts_cents: int
    quotes_cents: int  # quotes and projects
    free_cents: int


class SourcesOut(BaseModel):
    contracts_cents: int
    quotes_cents: int
    free_cents: int


class ClientRevenueOut(BaseModel):
    client_id: uuid.UUID
    name: str
    revenue_ht_cents: int


class ProfitRowOut(BaseModel):
    kind: Literal["contract", "project"]
    id: uuid.UUID
    label: str
    client_name: str
    sold_cents: int | None  # the contract's price over its days of the year, the project's quote
    invoiced_cents: int
    cost_cents: int | None
    margin_bp: int | None  # on what was invoiced, else on what was sold; None without hours
    href: str


class AgentYearOut(BaseModel):
    agent_id: uuid.UUID
    name: str
    minutes: int
    days: int  # Paris days with an arrival
    cost_cents: int | None


class QuoteYearOut(BaseModel):
    success_rate_bp: int | None
    average_decision_days: int | None
    won_ht_cents: int
    lost_ht_cents: int
    average_margin_bp: int | None  # weighted by the amounts


class ContractYearOut(BaseModel):
    recurring_yearly_cents: int
    recurring_monthly_cents: int
    visits_done: int
    visits_planned: int  # not cancelled, up to today


class StatsOut(BaseModel):
    year: int
    figures: FiguresOut
    months: list[MonthOut]
    sources: SourcesOut
    top_clients: list[ClientRevenueOut]
    profitability: list[ProfitRowOut]
    agents: list[AgentYearOut]
    quotes: QuoteYearOut
    contracts: ContractYearOut


class PayrollLineOut(BaseModel):
    visit_id: uuid.UUID
    day: date  # Paris day of the arrival
    client_name: str
    title: str
    arrived_at: datetime
    left_at: datetime | None
    minutes: int  # 0 while it has to be corrected
    corrected: bool  # changed by the office
    to_fix: bool  # an arrival without a departure: never counted


class PayrollAgentOut(BaseModel):
    agent_id: uuid.UUID
    name: str
    minutes: int
    night_minutes: int  # « dont » nuit (21 h – 6 h)
    sunday_minutes: int  # « dont » dimanche
    holiday_minutes: int  # « dont » jours fériés
    days: int
    cost_cents: int | None  # at the person's hourly cost, else the Profile's loaded cost
    to_fix: int
    lines: list[PayrollLineOut]


class PayrollOut(BaseModel):
    month: str  # AAAA-MM
    agents: list[PayrollAgentOut]
