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
        balance = _parse_balance(raw.get("balance"))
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
        for field_name, cond in rule.when.items():
            errors.extend(_range_errors(rule.rule_id, field_name, cond))
    if plan.balance.metric not in {"potential", "accounts"}:
        errors.append(f"balance.metric inválido: '{plan.balance.metric}'")
    if errors:
        raise PlanValidationError("; ".join(errors))


def _range_errors(rule_id: str, field_name: str, cond: Any) -> list[str]:
    """Faixa {min, max}: só essas chaves, valores numéricos e min < max.

    Sem esta checagem, um erro de digitação como ``{mni: 10}`` virava uma faixa vazia
    e a regra passava a casar com qualquer conta.
    """
    if not isinstance(cond, dict):
        return []
    where = f"regra '{rule_id}', campo '{field_name}'"
    errors = []
    extra = set(cond) - {"min", "max"}
    if extra:
        errors.append(f"{where}: faixa aceita só 'min' e 'max', recebeu {sorted(map(str, extra))}")
    if not ({"min", "max"} & set(cond)):
        errors.append(f"{where}: faixa sem 'min' nem 'max'")
    bounds = {k: cond[k] for k in ("min", "max") if cond.get(k) is not None}
    bad = [k for k, v in bounds.items() if isinstance(v, bool) or not isinstance(v, (int, float))]
    if bad:
        errors.append(f"{where}: {', '.join(bad)} deve ser numérico")
    elif len(bounds) == 2 and bounds["min"] >= bounds["max"]:
        errors.append(f"{where}: min ({bounds['min']}) deve ser menor que max ({bounds['max']})")
    return errors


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


BALANCE_KEYS = frozenset(BalanceConfig.__dataclass_fields__)


def _parse_balance(raw_balance: Any) -> BalanceConfig:
    """Seção `balance`: só chaves conhecidas e `sticky` booleano.

    Sem isso, um erro de digitação como ``tolernce: 0.3`` estourava ``TypeError`` com
    traceback, e ``sticky: "false"`` (entre aspas) virava texto não vazio, ou seja, ligado.
    """
    if raw_balance is None:
        return BalanceConfig()
    if not isinstance(raw_balance, dict):
        raise PlanValidationError(f"balance deve ser um mapeamento, recebido {type(raw_balance).__name__}")
    errors = []
    unknown = set(raw_balance) - BALANCE_KEYS
    if unknown:
        errors.append(f"balance aceita só {sorted(BALANCE_KEYS)}, recebeu {sorted(map(str, unknown))}")
    if "sticky" in raw_balance and not isinstance(raw_balance["sticky"], bool):
        errors.append(f"balance.sticky deve ser true ou false (recebeu {raw_balance['sticky']!r})")
    if errors:
        raise PlanValidationError("; ".join(errors))
    return BalanceConfig(**raw_balance)
