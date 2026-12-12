from pathlib import Path

import pytest
import yaml

from territory_engine.models import Account

ROOT = Path(__file__).resolve().parents[1]


def make_account(acc_id="ACC-1", region="Sudeste", industry="Varejo", employees=50, potential=100.0, revenue=1e6):
    return Account(acc_id, f"Empresa {acc_id}", region, industry, employees, revenue, potential)


@pytest.fixture
def raw_plan():
    return {
        "plan": "T1",
        "fiscal_year": 2026,
        "balance": {"metric": "potential", "tolerance": 0.1, "sticky": True},
        "reps": [{"id": "A"}, {"id": "B"}, {"id": "C"}, {"id": "D", "capacity": 0.5}],
        "territories": [
            {"id": "ENT", "reps": ["A"]},
            {"id": "SMB", "reps": ["B", "C", "D"]},
        ],
        "rules": [
            {"id": "big-tech", "priority": 5, "territory": "ENT",
             "when": {"industry": ["Tecnologia"], "employees": {"min": 500}}},
            {"id": "ent", "priority": 10, "territory": "ENT", "when": {"segment": "Enterprise"}},
            {"id": "smb", "priority": 90, "territory": "SMB", "when": {"segment": "SMB"}},
        ],
        "fallback": "SMB",
    }


@pytest.fixture
def plan_files():
    return {
        "fy26": yaml.safe_load((ROOT / "config" / "plan_fy2026.yaml").read_text(encoding="utf-8")),
        "fy27": yaml.safe_load((ROOT / "config" / "plan_fy2027.yaml").read_text(encoding="utf-8")),
    }
