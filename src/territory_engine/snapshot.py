"""Versionamento de planos: snapshots imutáveis em JSON."""
from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .engine import rep_loads
from .models import Account, Assignment

SCHEMA_VERSION = 1


@dataclass
class PlanSnapshot:
    plan_id: str
    fiscal_year: int
    created_at: str
    plan_hash: str
    plan_config: dict[str, Any]
    assignments: list[Assignment]

    @property
    def owners(self) -> dict[str, str]:
        return {a.account_id: a.owner for a in self.assignments}

    def by_account(self) -> dict[str, Assignment]:
        return {a.account_id: a for a in self.assignments}

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "plan_id": self.plan_id,
            "fiscal_year": self.fiscal_year,
            "created_at": self.created_at,
            "plan_hash": self.plan_hash,
            "plan_config": self.plan_config,
            "summary": {
                "accounts": len(self.assignments),
                "reps": {k: v for k, v in sorted(rep_loads(self.assignments).items())},
            },
            "assignments": [a.to_dict() for a in self.assignments],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PlanSnapshot":
        return cls(
            plan_id=data["plan_id"],
            fiscal_year=int(data["fiscal_year"]),
            created_at=data["created_at"],
            plan_hash=data["plan_hash"],
            plan_config=data["plan_config"],
            assignments=[Assignment(**a) for a in data["assignments"]],
        )


def hash_config(raw: dict[str, Any]) -> str:
    payload = json.dumps(raw, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:12]


def build_snapshot(raw_config: dict[str, Any], assignments: list[Assignment]) -> PlanSnapshot:
    return PlanSnapshot(
        plan_id=str(raw_config["plan"]),
        fiscal_year=int(raw_config["fiscal_year"]),
        created_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        plan_hash=hash_config(raw_config),
        plan_config=raw_config,
        assignments=assignments,
    )


def save_snapshot(snapshot: PlanSnapshot, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(snapshot.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def load_snapshot(path: str | Path) -> PlanSnapshot:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        return PlanSnapshot.from_dict(data)
    except (KeyError, TypeError) as exc:
        raise ValueError(f"{path}: snapshot inválido ({type(exc).__name__}: {exc})") from exc


def load_accounts(path: str | Path) -> list[Account]:
    accounts: list[Account] = []
    with open(path, encoding="utf-8", newline="") as fh:
        # linha 1 é o cabeçalho; a numeração bate com a do editor/planilha
        for line, row in enumerate(csv.DictReader(fh), start=2):
            try:
                accounts.append(Account.from_dict(row))
            except KeyError as exc:
                raise ValueError(f"{path}: coluna obrigatória ausente: {exc}") from exc
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{path}, linha {line}: valor inválido ({exc})") from exc
    return accounts


def export_assignments_csv(snapshot: PlanSnapshot, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["account_id", "name", "segment", "region", "industry", "potential", "territory", "rule_id", "owner", "reason"]
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for a in snapshot.assignments:
            writer.writerow(
                {
                    "account_id": a.account_id,
                    "name": a.account["name"],
                    "segment": a.account["segment"],
                    "region": a.account["region"],
                    "industry": a.account["industry"],
                    "potential": a.account["potential"],
                    "territory": a.territory,
                    "rule_id": a.rule_id,
                    "owner": a.owner,
                    "reason": a.reason,
                }
            )
    return path
