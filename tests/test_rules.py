import copy

import pytest

from conftest import make_account
from territory_engine.models import segment_for
from territory_engine.rules import PlanValidationError, condition_matches, match_rule, parse_plan


@pytest.mark.parametrize("emp,seg", [(5, "SMB"), (99, "SMB"), (100, "MidMarket"), (999, "MidMarket"), (1000, "Enterprise")])
def test_segment_thresholds(emp, seg):
    assert segment_for(emp) == seg


def test_condition_types():
    assert condition_matches("Sul", ["Sul", "Norte"])
    assert not condition_matches("Sudeste", ["Sul"])
    assert condition_matches("SMB", "SMB")
    assert condition_matches(500, {"min": 500})
    assert not condition_matches(500, {"max": 500})  # max é exclusivo
    assert condition_matches(10, {"min": 1, "max": 20})


def test_priority_order_first_match_wins(raw_plan):
    plan = parse_plan(raw_plan)
    tech = make_account(industry="Tecnologia", employees=1500)
    assert match_rule(plan, tech).rule_id == "big-tech"  # também bate 'ent', mas tem prioridade menor
    ent = make_account(industry="Varejo", employees=1500)
    assert match_rule(plan, ent).rule_id == "ent"


def test_no_match_returns_none(raw_plan):
    plan = parse_plan(raw_plan)
    assert match_rule(plan, make_account(employees=300)) is None  # MidMarket sem regra


def test_validation_catches_bad_references(raw_plan):
    bad = copy.deepcopy(raw_plan)
    bad["rules"][0]["territory"] = "NAO-EXISTE"
    bad["territories"][0]["reps"] = ["FANTASMA"]
    bad["rules"][1]["when"] = {"cor": "azul"}
    with pytest.raises(PlanValidationError) as exc:
        parse_plan(bad)
    msg = str(exc.value)
    assert "NAO-EXISTE" in msg and "FANTASMA" in msg and "cor" in msg


@pytest.mark.parametrize("cond, trecho", [
    ({"mni": 10}, "mni"),            # erro de digitação: antes casava com qualquer conta
    ({}, "sem 'min' nem 'max'"),
    ({"min": "mil"}, "numérico"),
    ({"min": 500, "max": 100}, "menor que max"),
])
def test_validation_catches_bad_ranges(raw_plan, cond, trecho):
    bad = copy.deepcopy(raw_plan)
    bad["rules"][0]["when"] = {"employees": cond}
    with pytest.raises(PlanValidationError) as exc:
        parse_plan(bad)
    assert trecho in str(exc.value)


def test_validation_catches_duplicate_ids(raw_plan):
    bad = copy.deepcopy(raw_plan)
    bad["reps"].append(copy.deepcopy(bad["reps"][0]))
    bad["territories"].append(copy.deepcopy(bad["territories"][0]))
    with pytest.raises(PlanValidationError) as exc:
        parse_plan(bad)
    msg = str(exc.value)
    assert f"vendedor duplicado '{raw_plan['reps'][0]['id']}'" in msg
    assert f"território duplicado '{raw_plan['territories'][0]['id']}'" in msg


@pytest.mark.parametrize("capacity", [0, -1])
def test_validation_catches_non_positive_capacity(raw_plan, capacity):
    bad = copy.deepcopy(raw_plan)
    bad["reps"][0]["capacity"] = capacity
    with pytest.raises(PlanValidationError, match="capacity deve ser maior que zero"):
        parse_plan(bad)


@pytest.mark.parametrize("tolerance", [-0.1, "10%"])
def test_validation_catches_bad_tolerance(raw_plan, tolerance):
    bad = copy.deepcopy(raw_plan)
    bad["balance"] = {"tolerance": tolerance}
    with pytest.raises(PlanValidationError, match="balance.tolerance"):
        parse_plan(bad)


def test_valid_ranges_are_accepted(raw_plan):
    ok = copy.deepcopy(raw_plan)
    ok["rules"][0]["when"] = {"employees": {"min": 100, "max": 500}, "annual_revenue": {"max": 1e6}}
    parse_plan(ok)


def test_missing_required_field(raw_plan):
    del raw_plan["fallback"]
    with pytest.raises(PlanValidationError):
        parse_plan(raw_plan)


def test_shipped_plans_are_valid(plan_files):
    for raw in plan_files.values():
        parse_plan(raw)
