"""Modelos de domínio: contas, vendedores, territórios, regras e plano."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

SEGMENTS = ("SMB", "MidMarket", "Enterprise")


def segment_for(employees: int) -> str:
    """Classifica o porte da conta pelo número de funcionários (regra genérica)."""
    if employees >= 1000:
        return "Enterprise"
    if employees >= 100:
        return "MidMarket"
    return "SMB"


@dataclass(frozen=True)
class Account:
    account_id: str
    name: str
    region: str
    industry: str
    employees: int
    annual_revenue: float
    potential: float

    @property
    def segment(self) -> str:
        return segment_for(self.employees)

    def attributes(self) -> dict[str, Any]:
        data = asdict(self)
        data["segment"] = self.segment
        return data

    @classmethod
    def from_dict(cls, row: dict[str, Any]) -> "Account":
        return cls(
            account_id=str(row["account_id"]),
            name=str(row["name"]),
            region=str(row["region"]),
            industry=str(row["industry"]),
            employees=int(row["employees"]),
            annual_revenue=float(row["annual_revenue"]),
            potential=float(row["potential"]),
        )


@dataclass(frozen=True)
class Rep:
    rep_id: str
    name: str
    capacity: float = 1.0


@dataclass(frozen=True)
class Territory:
    territory_id: str
    name: str
    reps: tuple[str, ...]


@dataclass(frozen=True)
class Rule:
    """Regra declarativa: se todas as condições de `when` baterem, a conta vai para `territory`."""

    rule_id: str
    territory: str
    priority: int
    when: dict[str, Any] = field(default_factory=dict)
    description: str = ""


@dataclass(frozen=True)
class BalanceConfig:
    metric: str = "potential"  # "potential" ou "accounts"
    tolerance: float = 0.15  # folga sobre a carga-alvo antes de tirar conta do dono atual
    sticky: bool = True  # tenta manter o dono anterior quando possível


@dataclass(frozen=True)
class PlanConfig:
    plan_id: str
    fiscal_year: int
    reps: dict[str, Rep]
    territories: dict[str, Territory]
    rules: tuple[Rule, ...]
    fallback_territory: str
    balance: BalanceConfig


@dataclass
class Assignment:
    account_id: str
    territory: str
    rule_id: str
    owner: str
    reason: str
    account: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
