import copy
from dataclasses import replace

from conftest import make_account
from territory_engine import diff as D
from territory_engine.cli import main
from territory_engine.engine import assign
from territory_engine.rules import parse_plan
from territory_engine.snapshot import build_snapshot, load_snapshot, save_snapshot
from territory_engine.synthetic import evolve, generate_base


def _snap(raw, accounts, previous=None):
    return build_snapshot(raw, assign(parse_plan(raw), accounts, previous_owners=previous))


def _reasons(diff):
    return {c.account_id: c.reason for c in diff.changes}


def test_snapshot_roundtrip(tmp_path, raw_plan):
    snap = _snap(raw_plan, [make_account("S1", employees=10)])
    path = save_snapshot(snap, tmp_path / "p.json")
    loaded = load_snapshot(path)
    assert loaded.owners == snap.owners and loaded.plan_hash == snap.plan_hash


def test_diff_new_removed_and_profile_change(raw_plan):
    a_keep = make_account("K", employees=10)
    a_gone = make_account("G", employees=10)
    a_grow = make_account("P", employees=50)
    old = _snap(raw_plan, [a_keep, a_gone, a_grow])
    new_accounts = [a_keep, replace(a_grow, employees=5000), make_account("N", employees=10)]
    new = _snap(raw_plan, new_accounts, previous=old.owners)
    r = _reasons(D.diff_plans(old, new))
    assert r["G"] == D.REMOVED_ACCOUNT
    assert r["N"] == D.NEW_ACCOUNT
    assert r["P"] == D.PROFILE_CHANGED
    assert r.get("K") in (None, D.REBALANCED)  # pode ser rebalanceada, nunca outro motivo


def test_diff_rules_changed(raw_plan):
    acc = make_account("T", industry="Tecnologia", employees=300)  # MidMarket -> fallback SMB
    old = _snap(raw_plan, [acc])
    raw2 = copy.deepcopy(raw_plan)
    raw2["plan"] = "T2"
    raw2["rules"][0]["when"]["employees"] = {"min": 200}  # corte do 'big-tech' cai
    new = _snap(raw2, [acc], previous=old.owners)
    change = D.diff_plans(old, new).changes[0]
    assert change.reason == D.RULES_CHANGED and change.new_territory == "ENT"


def test_diff_rep_departed(raw_plan):
    acc = make_account("E", employees=2000)
    old = _snap(raw_plan, [acc])
    raw2 = copy.deepcopy(raw_plan)
    raw2["reps"].append({"id": "Z"})
    raw2["territories"][0]["reps"] = ["Z"]
    new = _snap(raw2, [acc], previous=old.owners)
    assert _reasons(D.diff_plans(old, new))["E"] == D.REP_DEPARTED


def test_diff_rebalanced(raw_plan):
    accounts = [make_account(f"S{i}", employees=10, potential=100) for i in range(6)]
    old = _snap(raw_plan, accounts, previous={a.account_id: "B" for a in accounts})
    raw2 = copy.deepcopy(raw_plan)
    raw2["reps"].append({"id": "E"})
    raw2["territories"][1]["reps"].append("E")
    new = _snap(raw2, accounts, previous=old.owners)
    d = D.diff_plans(old, new)
    assert set(_reasons(d).values()) <= {D.REBALANCED}
    md = D.render_markdown(d)
    assert "Impacto por vendedor" in md


def test_markdown_escapes_pipe_and_newline():
    # Nome com "|" ou quebra de linha (comum em CRM) quebrava as colunas da tabela.
    change = D.AccountChange("A1", "Acme | Filial\nSul", D.REBALANCED, "carga | detalhe",
                             "R|1", "R2", "T1", "T1", 1000.0)
    d = D.PlanDiff("P1", "P2", 1, 1, 0, [change])
    md = D.render_markdown(d)
    row = next(line for line in md.splitlines() if line.startswith("| A1 "))
    assert "Acme \\| Filial Sul" in row and "carga \\| detalhe" in row
    assert row.replace("\\|", "").count("|") == 8  # 7 colunas -> 8 separadores
    assert "| R\\|1 |" in md  # tabela de impacto por vendedor


def test_synthetic_is_deterministic_and_evolves():
    a, b = generate_base(50, seed=1), generate_base(50, seed=1)
    assert a == b
    nxt = evolve(a, seed=2)
    assert {x.account_id for x in nxt} != {x.account_id for x in a}
    assert all("(ficticia)" in x.name for x in nxt)


def test_cli_end_to_end(tmp_path, capsys):
    from conftest import ROOT

    data = tmp_path / "data"
    assert main(["generate-data", "--n", "120", "--out", str(data)]) == 0
    p26, p27 = tmp_path / "FY2026.json", tmp_path / "FY2027.json"
    assert main(["assign", "--rules", str(ROOT / "config/plan_fy2026.yaml"),
                 "--accounts", str(data / "accounts_fy2026.csv"), "--out", str(p26)]) == 0
    assert main(["assign", "--rules", str(ROOT / "config/plan_fy2027.yaml"),
                 "--accounts", str(data / "accounts_fy2027.csv"), "--previous", str(p26), "--out", str(p27)]) == 0
    report = tmp_path / "diff.md"
    assert main(["diff", str(p26), str(p27), "--out", str(report), "--csv", str(tmp_path / "diff.csv")]) == 0
    text = report.read_text(encoding="utf-8")
    assert "FY2026 -> FY2027" in text and "rep_departed" in text
