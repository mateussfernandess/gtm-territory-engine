"""Gerador de dados 100% sintéticos (empresas fictícias via Faker).

Gera uma base para o ano N e uma evolução para o ano N+1 com churn, contas novas,
crescimento/encolhimento de porte e mudanças de sede — o suficiente para exercitar o diff.
"""
from __future__ import annotations

import csv
import random
from dataclasses import replace
from pathlib import Path

from faker import Faker

from .models import Account

REGIONS = ("Norte", "Nordeste", "Centro-Oeste", "Sudeste", "Sul")
REGION_WEIGHTS = (0.07, 0.18, 0.10, 0.45, 0.20)
INDUSTRIES = ("Varejo", "Tecnologia", "Saude", "Industria", "Financeiro", "Educacao", "Logistica", "Agro")
INDUSTRY_FACTOR = {
    "Varejo": 0.8, "Tecnologia": 1.4, "Saude": 1.1, "Industria": 1.0,
    "Financeiro": 1.3, "Educacao": 0.7, "Logistica": 0.9, "Agro": 1.0,
}
FIELDS = ["account_id", "name", "region", "industry", "employees", "annual_revenue", "potential"]


def _potential(revenue: float, industry: str, rng: random.Random) -> float:
    return round(revenue * 0.015 * INDUSTRY_FACTOR[industry] * rng.uniform(0.7, 1.3), 0)


def _new_account(idx: int, fake: Faker, rng: random.Random) -> Account:
    employees = max(5, int(rng.lognormvariate(4.6, 1.4)))
    industry = rng.choice(INDUSTRIES)
    revenue = round(employees * rng.uniform(150_000, 450_000), 0)
    return Account(
        account_id=f"ACC-{idx:05d}",
        name=f"{fake.unique.company()} (ficticia)",
        region=rng.choices(REGIONS, REGION_WEIGHTS)[0],
        industry=industry,
        employees=employees,
        annual_revenue=revenue,
        potential=_potential(revenue, industry, rng),
    )


def generate_base(n: int, seed: int = 42) -> list[Account]:
    rng = random.Random(seed)
    fake = Faker("pt_BR")
    fake.seed_instance(seed)
    return [_new_account(i + 1, fake, rng) for i in range(n)]


def evolve(
    accounts: list[Account],
    seed: int = 43,
    churn_rate: float = 0.05,
    new_rate: float = 0.08,
    resize_rate: float = 0.20,
    relocate_rate: float = 0.03,
) -> list[Account]:
    """Simula a base do ano seguinte."""
    rng = random.Random(seed)
    fake = Faker("pt_BR")
    fake.seed_instance(seed)
    out: list[Account] = []
    for acc in accounts:
        if rng.random() < churn_rate:
            continue
        if rng.random() < resize_rate:
            factor = rng.choice([rng.uniform(0.5, 0.9), rng.uniform(1.2, 3.0)])
            employees = max(5, int(acc.employees * factor))
            revenue = round(acc.annual_revenue * factor, 0)
            acc = replace(acc, employees=employees, annual_revenue=revenue,
                          potential=_potential(revenue, acc.industry, rng))
        if rng.random() < relocate_rate:
            acc = replace(acc, region=rng.choice([r for r in REGIONS if r != acc.region]))
        out.append(acc)
    next_id = max(int(a.account_id.split("-")[1]) for a in accounts) + 1
    for i in range(int(len(accounts) * new_rate)):
        out.append(_new_account(next_id + i, fake, rng))
    return out


def write_accounts(accounts: list[Account], path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        writer.writeheader()
        for a in accounts:
            writer.writerow({f: getattr(a, f) for f in FIELDS})
    return path
