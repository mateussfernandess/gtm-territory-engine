"""Carregamento e avaliação das regras declarativas (YAML)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .models import Account, BalanceConfig, PlanConfig, Rep, Rule, Territory

SUPPORTED_FIELDS = {"region", "segment", "industry", "employees", "annual_revenue", "potential"}


class PlanValidationError(ValueError):
    pass


def load_plan(path: str | Path) -> PlanConfig:
    with open(path, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    return parse_plan(raw)


def parse_plan(raw: dict[str, Any]) -> PlanConfig:
    try:
        reps = {
            r["id"]: Rep(rep_id=r["id"], name=r.get("name", r["id"]), capacity=float(r.get("capacity", 1.0)))
            for r in raw["reps"]
        }
        territories = {
            t["id"]: Territory(territory_id=t["id"], name=t.get("name", t["id"]), reps=tuple(t["reps"]))
            for t in raw["territories"]
        }
        rules = tuple(
            sorted(
                (
                    Rule(
                        rule_id=r["id"],
                        territory=r["territory"],
                        priority=int(r.get("priority", 100)),
                        when=dict(r.get("when") or {}),
                        description=r.get("description", ""),
                    )
                    for r in raw.get("rules", [])
                ),
                key=lambda rule: (rule.priority, rule.rule_id),
            )
        )
        balance = BalanceConfig(**(raw.get("balance") or {}))
        plan = PlanConfig(
            plan_id=str(raw["plan"]),
            fiscal_year=int(raw["fiscal_year"]),
            reps=reps,
            territories=territories,
            rules=rules,
            fallback_territory=raw["fallback"],
            balance=balance,
        )
    except KeyError as exc:
        raise PlanValidationError(f"Campo obrigatório ausente no plano: {exc}") from exc
    validate_plan(plan)
    return plan


def validate_plan(plan: PlanConfig) -> None:
    errors: list[str] = []
    if plan.fallback_territory not in plan.territories:
        errors.append(f"fallback '{plan.fallback_territory}' não é um território definido")
    for terr in plan.territories.values():
        if not terr.reps:
            errors.append(f"território '{terr.territory_id}' não tem vendedores")
        for rep_id in terr.reps:
            if rep_id not in plan.reps:
                errors.append(f"território '{terr.territory_id}' referencia vendedor inexistente '{rep_id}'")
    seen: set[str] = set()
    for rule in plan.rules:
        if rule.rule_id in seen:
            errors.append(f"regra duplicada '{rule.rule_id}'")
        seen.add(rule.rule_id)
        if rule.territory not in plan.territories:
            errors.append(f"regra '{rule.rule_id}' aponta para território inexistente '{rule.territory}'")
        unknown = set(rule.when) - SUPPORTED_FIELDS
        if unknown:
            errors.append(f"regra '{rule.rule_id}' usa campos não suportados: {sorted(unknown)}")
    if plan.balance.metric not in {"potential", "accounts"}:
        errors.append(f"balance.metric inválido: '{plan.balance.metric}'")
    if errors:
        raise PlanValidationError("; ".join(errors))


def condition_matches(value: Any, condition: Any) -> bool:
    """Condição pode ser: lista (pertinência), dict com min/max (faixa) ou valor escalar (igualdade)."""
    if isinstance(condition, dict):
        lo, hi = condition.get("min"), condition.get("max")
        if lo is not None and value < lo:
            return False
        if hi is not None and value >= hi:
            return False
        return True
    if isinstance(condition, (list, tuple, set)):
        return value in condition
    return value == condition


def rule_matches(rule: Rule, account: Account) -> bool:
    attrs = account.attributes()
    return all(condition_matches(attrs[field], cond) for field, cond in rule.when.items())


def match_rule(plan: PlanConfig, account: Account) -> Rule | None:
    """Retorna a primeira regra (menor prioridade numérica) que bate, ou None."""
    for rule in plan.rules:
        if rule_matches(rule, account):
            return rule
    return None
