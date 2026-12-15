"""Diff entre duas versões de plano: quem mudou de dono, por quê e com qual impacto."""
from __future__ import annotations

import csv
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .engine import FALLBACK_RULE_ID
from .models import Account
from .rules import match_rule, parse_plan
from .snapshot import PlanSnapshot

# Motivos de mudança (do mais "estrutural" para o mais operacional)
NEW_ACCOUNT = "new_account"
REMOVED_ACCOUNT = "removed_account"
RULES_CHANGED = "rules_changed"
PROFILE_CHANGED = "account_profile_changed"
REP_DEPARTED = "rep_departed"
REBALANCED = "rebalanced"

REASON_LABELS = {
    NEW_ACCOUNT: "Conta nova na base",
    REMOVED_ACCOUNT: "Conta saiu da base",
    RULES_CHANGED: "Regras de território mudaram",
    PROFILE_CHANGED: "Perfil da conta mudou (porte/região/setor)",
    REP_DEPARTED: "Vendedor anterior saiu do território",
    REBALANCED: "Rebalanceamento de carga no território",
}

PROFILE_FIELDS = ("region", "segment", "industry", "employees", "annual_revenue")


@dataclass
class AccountChange:
    account_id: str
    name: str
    reason: str
    detail: str
    old_owner: str | None
    new_owner: str | None
    old_territory: str | None
    new_territory: str | None
    potential: float


@dataclass
class PlanDiff:
    old_plan: str
    new_plan: str
    total_accounts_old: int
    total_accounts_new: int
    unchanged: int
    changes: list[AccountChange] = field(default_factory=list)

    @property
    def moved(self) -> list[AccountChange]:
        return [c for c in self.changes if c.reason not in (NEW_ACCOUNT, REMOVED_ACCOUNT)]

    def reason_counts(self) -> Counter:
        return Counter(c.reason for c in self.changes)

    def rep_impact(self) -> dict[str, dict[str, float]]:
        """Por vendedor: contas/potencial ganhos e perdidos."""
        impact: dict[str, dict[str, float]] = defaultdict(
            lambda: {"gained": 0, "lost": 0, "potential_gained": 0.0, "potential_lost": 0.0}
        )
        for c in self.changes:
            if c.new_owner:
                impact[c.new_owner]["gained"] += 1
                impact[c.new_owner]["potential_gained"] += c.potential
            if c.old_owner:
                impact[c.old_owner]["lost"] += 1
                impact[c.old_owner]["potential_lost"] += c.potential
        for v in impact.values():
            v["net_potential"] = v["potential_gained"] - v["potential_lost"]
        return dict(sorted(impact.items()))


def _fmt(value: Any) -> str:
    return f"{value:,.0f}" if isinstance(value, (int, float)) else str(value)


def _md(value: Any) -> str:
    """Texto seguro para célula de tabela Markdown: `|` escapado e quebras de linha viram espaço."""
    return " ".join(str(value).split()).replace("|", "\\|")


def _profile_delta(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    return [f"{f}: {_fmt(old[f])} -> {_fmt(new[f])}" for f in PROFILE_FIELDS if old.get(f) != new.get(f)]


def diff_plans(old: PlanSnapshot, new: PlanSnapshot) -> PlanDiff:
    old_plan_cfg = parse_plan(old.plan_config)
    new_plan_cfg = parse_plan(new.plan_config)
    old_by, new_by = old.by_account(), new.by_account()

    result = PlanDiff(
        old_plan=old.plan_id,
        new_plan=new.plan_id,
        total_accounts_old=len(old_by),
        total_accounts_new=len(new_by),
        unchanged=0,
    )

    for acc_id in sorted(set(old_by) | set(new_by)):
        o, n = old_by.get(acc_id), new_by.get(acc_id)
        if o is None:
            result.changes.append(
                AccountChange(acc_id, n.account["name"], NEW_ACCOUNT, f"entrou via regra '{n.rule_id}'",
                              None, n.owner, None, n.territory, float(n.account["potential"]))
            )
            continue
        if n is None:
            result.changes.append(
                AccountChange(acc_id, o.account["name"], REMOVED_ACCOUNT, "não consta na base do novo plano",
                              o.owner, None, o.territory, None, float(o.account["potential"]))
            )
            continue
        if o.owner == n.owner:
            result.unchanged += 1
            continue

        potential = float(n.account["potential"])
        if o.territory != n.territory or o.rule_id != n.rule_id:
            # Contrafactual: a conta com o perfil NOVO, avaliada pelas regras ANTIGAS, cairia onde?
            new_account = Account.from_dict(n.account)
            old_rule = match_rule(old_plan_cfg, new_account)
            old_rule_id = old_rule.rule_id if old_rule else FALLBACK_RULE_ID
            delta = _profile_delta(o.account, n.account)
            if old_rule_id != o.rule_id and delta:
                reason, detail = PROFILE_CHANGED, "; ".join(delta)
            else:
                reason = RULES_CHANGED
                detail = f"regra '{o.rule_id}' ({o.territory}) -> '{n.rule_id}' ({n.territory})"
        elif o.owner not in new_plan_cfg.territories[n.territory].reps:
            reason = REP_DEPARTED
            still_active = o.owner in new_plan_cfg.reps
            detail = f"{o.owner} {'foi realocado para outro território' if still_active else 'não está no novo plano'}"
        else:
            reason, detail = REBALANCED, f"carga redistribuída dentro de {n.territory}"

        result.changes.append(
            AccountChange(acc_id, n.account["name"], reason, detail, o.owner, n.owner, o.territory, n.territory, potential)
        )
    return result


def render_markdown(diff: PlanDiff, top: int = 20) -> str:
    lines = [
        f"# Diff de plano de territórios: {diff.old_plan} -> {diff.new_plan}",
        "",
        "## Resumo",
        "",
        f"- Contas em {diff.old_plan}: **{diff.total_accounts_old}** | em {diff.new_plan}: **{diff.total_accounts_new}**",
        f"- Contas que mantiveram o dono: **{diff.unchanged}**",
        f"- Contas que mudaram de dono: **{len(diff.moved)}**",
        f"- Potencial movido entre vendedores: **{sum(c.potential for c in diff.moved):,.0f}**",
        "",
        "## Mudanças por motivo",
        "",
        "| Motivo | Descrição | Contas | Potencial |",
        "|---|---|---:|---:|",
    ]
    counts = diff.reason_counts()
    for reason, label in REASON_LABELS.items():
        if counts.get(reason):
            pot = sum(c.potential for c in diff.changes if c.reason == reason)
            lines.append(f"| `{reason}` | {label} | {counts[reason]} | {pot:,.0f} |")

    lines += ["", "## Impacto por vendedor", "", "| Vendedor | Ganhou | Perdeu | Potencial líquido |", "|---|---:|---:|---:|"]
    for rep, v in diff.rep_impact().items():
        lines.append(f"| {_md(rep)} | {v['gained']} | {v['lost']} | {v['net_potential']:+,.0f} |")

    lines += [
        "",
        f"## Maiores movimentações (top {top} por potencial)",
        "",
        "| Conta | Nome | De | Para | Motivo | Detalhe | Potencial |",
        "|---|---|---|---|---|---|---:|",
    ]
    for c in sorted(diff.moved, key=lambda c: -c.potential)[:top]:
        lines.append(
            f"| {_md(c.account_id)} | {_md(c.name)} | {_md(c.old_owner)} ({_md(c.old_territory)}) "
            f"| {_md(c.new_owner)} ({_md(c.new_territory)}) | `{c.reason}` | {_md(c.detail)} | {c.potential:,.0f} |"
        )
    return "\n".join(lines) + "\n"


def export_changes_csv(diff: PlanDiff, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(AccountChange.__dataclass_fields__)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for c in diff.changes:
            writer.writerow(asdict(c))
    return path
