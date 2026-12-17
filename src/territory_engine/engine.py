"""Motor de atribuição: regra -> território -> vendedor (com balanceamento de carga)."""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Iterable, Mapping

from .models import Account, Assignment, PlanConfig
from .rules import match_rule

FALLBACK_RULE_ID = "__fallback__"
KEPT_OWNER = "kept_previous_owner"
BALANCED = "balanced_assignment"


def account_weight(account: Account, metric: str) -> float:
    return 1.0 if metric == "accounts" else max(account.potential, 0.0)


def route_to_territories(plan: PlanConfig, accounts: Iterable[Account]) -> dict[str, list[tuple[Account, str]]]:
    """Etapa 1: cada conta cai no território da primeira regra que bate (ou no fallback)."""
    buckets: dict[str, list[tuple[Account, str]]] = defaultdict(list)
    for account in accounts:
        rule = match_rule(plan, account)
        if rule is None:
            buckets[plan.fallback_territory].append((account, FALLBACK_RULE_ID))
        else:
            buckets[rule.territory].append((account, rule.rule_id))
    return buckets


def balance_territory(
    plan: PlanConfig,
    territory_id: str,
    members: list[tuple[Account, str]],
    previous_owners: Mapping[str, str] | None = None,
) -> list[Assignment]:
    """Etapa 2: distribui as contas do território entre os vendedores.

    - Se `sticky`, mantém o dono anterior enquanto a carga dele não passar de alvo * (1 + tolerance).
    - O restante é distribuído de forma gulosa (maior peso primeiro -> vendedor com menor carga relativa).
    """
    previous_owners = previous_owners or {}
    cfg = plan.balance
    reps = [plan.reps[r] for r in plan.territories[territory_id].reps]
    total_capacity = sum(r.capacity for r in reps) or 1.0
    total_weight = sum(account_weight(a, cfg.metric) for a, _ in members)
    target = {r.rep_id: total_weight * r.capacity / total_capacity for r in reps}
    load = {r.rep_id: 0.0 for r in reps}
    capacity = {r.rep_id: r.capacity for r in reps}

    ordered = sorted(members, key=lambda m: (-account_weight(m[0], cfg.metric), m[0].account_id))
    result: list[Assignment] = []
    pending: list[tuple[Account, str]] = []

    for account, rule_id in ordered:
        prev = previous_owners.get(account.account_id)
        w = account_weight(account, cfg.metric)
        if cfg.sticky and prev in load and load[prev] + w <= target[prev] * (1 + cfg.tolerance) + 1e-9:
            load[prev] += w
            result.append(_assignment(account, territory_id, rule_id, prev, KEPT_OWNER))
        else:
            pending.append((account, rule_id))

    for account, rule_id in pending:
        w = account_weight(account, cfg.metric)
        rep_id = min(load, key=lambda r: ((load[r] + w) / capacity[r], r))
        load[rep_id] += w
        result.append(_assignment(account, territory_id, rule_id, rep_id, BALANCED))
    return result


def _assignment(account: Account, territory: str, rule_id: str, owner: str, reason: str) -> Assignment:
    return Assignment(
        account_id=account.account_id,
        territory=territory,
        rule_id=rule_id,
        owner=owner,
        reason=reason,
        account=account.attributes(),
    )


def assign(
    plan: PlanConfig,
    accounts: Iterable[Account],
    previous_owners: Mapping[str, str] | None = None,
) -> list[Assignment]:
    """Executa o plano completo e devolve as atribuições ordenadas por conta."""
    accounts = list(accounts)
    _check_unique_ids(accounts)
    buckets = route_to_territories(plan, accounts)
    assignments: list[Assignment] = []
    for territory_id in sorted(buckets):
        assignments.extend(balance_territory(plan, territory_id, buckets[territory_id], previous_owners))
    return sorted(assignments, key=lambda a: a.account_id)


def _check_unique_ids(accounts: list[Account]) -> None:
    """Barra `account_id` repetido na base.

    Sem isso, a conta repetida ganhava duas atribuições (às vezes com donos diferentes),
    contava em dobro na carga dos vendedores e o snapshot/diff guardava só uma delas em silêncio.
    """
    counts = Counter(a.account_id for a in accounts)
    dups = sorted(acc_id for acc_id, n in counts.items() if n > 1)
    if dups:
        shown = ", ".join(dups[:10]) + (f" (e mais {len(dups) - 10})" if len(dups) > 10 else "")
        raise ValueError(f"account_id duplicado na base de contas: {shown}")


def rep_loads(assignments: Iterable[Assignment]) -> dict[str, dict[str, float]]:
    """Resumo por vendedor: nº de contas e potencial somado."""
    out: dict[str, dict[str, float]] = defaultdict(lambda: {"accounts": 0, "potential": 0.0})
    for a in assignments:
        out[a.owner]["accounts"] += 1
        out[a.owner]["potential"] += float(a.account["potential"])
    return dict(out)
