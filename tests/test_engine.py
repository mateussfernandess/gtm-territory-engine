import pytest
from conftest import make_account
from territory_engine.engine import BALANCED, FALLBACK_RULE_ID, KEPT_OWNER, assign, rep_loads
from territory_engine.rules import parse_plan


def test_routing_and_fallback(raw_plan):
    plan = parse_plan(raw_plan)
    accounts = [make_account("E1", employees=2000), make_account("S1", employees=10), make_account("M1", employees=300)]
    by_id = {a.account_id: a for a in assign(plan, accounts)}
    assert by_id["E1"].territory == "ENT" and by_id["E1"].owner == "A"
    assert by_id["S1"].territory == "SMB" and by_id["S1"].rule_id == "smb"
    assert by_id["M1"].territory == "SMB" and by_id["M1"].rule_id == FALLBACK_RULE_ID


def test_balance_respects_capacity(raw_plan):
    plan = parse_plan(raw_plan)
    accounts = [make_account(f"S{i}", employees=10, potential=100) for i in range(50)]
    loads = rep_loads(assign(plan, accounts))
    # B e C capacidade 1.0, D 0.5 -> D deve ficar com ~metade da carga de B/C
    assert loads["B"]["accounts"] == loads["C"]["accounts"] == 20
    assert loads["D"]["accounts"] == 10


def test_balance_by_account_count(raw_plan):
    raw_plan["balance"]["metric"] = "accounts"
    plan = parse_plan(raw_plan)
    accounts = [make_account("BIG", employees=10, potential=10_000)] + [
        make_account(f"S{i}", employees=10, potential=1) for i in range(9)
    ]
    loads = rep_loads(assign(plan, accounts))
    assert sorted(int(v["accounts"]) for v in loads.values()) == [2, 4, 4]


def test_sticky_keeps_previous_owner(raw_plan):
    plan = parse_plan(raw_plan)
    accounts = [make_account(f"S{i}", employees=10, potential=100) for i in range(10)]
    first = assign(plan, accounts)
    owners = {a.account_id: a.owner for a in first}
    second = assign(plan, accounts, previous_owners=owners)
    assert {a.account_id: a.owner for a in second} == owners
    assert all(a.reason == KEPT_OWNER for a in second)


def test_sticky_releases_overloaded_owner(raw_plan):
    plan = parse_plan(raw_plan)
    accounts = [make_account(f"S{i}", employees=10, potential=100) for i in range(10)]
    previous = {a.account_id: "B" for a in accounts}  # B tinha tudo
    result = assign(plan, accounts, previous_owners=previous)
    loads = rep_loads(result)
    assert loads["B"]["accounts"] <= 5  # alvo 4 (+10% de tolerância)
    assert any(a.reason == BALANCED for a in result)


def test_deterministic(raw_plan):
    plan = parse_plan(raw_plan)
    accounts = [make_account(f"S{i}", employees=10, potential=float(i * 7 % 13)) for i in range(30)]
    assert [a.to_dict() for a in assign(plan, accounts)] == [a.to_dict() for a in assign(plan, list(reversed(accounts)))]


def test_duplicate_account_id_is_rejected(raw_plan):
    plan = parse_plan(raw_plan)
    accounts = [
        make_account("S1", employees=10),
        make_account("E1", employees=2000),
        make_account("S1", employees=5000),  # mesmo id, perfil diferente: cairia em outro território
        make_account("S2", employees=10),
        make_account("S2", employees=10),
    ]
    with pytest.raises(ValueError, match=r"account_id duplicado.*: S1, S2$"):
        assign(plan, accounts)


def test_duplicate_check_accepts_generator(raw_plan):
    plan = parse_plan(raw_plan)
    accounts = (make_account(f"S{i}", employees=10) for i in range(5))
    assert len(assign(plan, accounts)) == 5
