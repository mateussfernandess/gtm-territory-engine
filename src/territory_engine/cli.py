"""CLI `gte`: gerar dados, executar plano, comparar versões."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from . import __version__
from .diff import diff_plans, export_changes_csv, render_markdown
from .engine import assign, rep_loads
from .rules import parse_plan
from .snapshot import build_snapshot, export_assignments_csv, load_accounts, load_snapshot, save_snapshot
from .synthetic import evolve, generate_base, write_accounts


def cmd_generate(args: argparse.Namespace) -> int:
    out = Path(args.out)
    base = generate_base(args.n, seed=args.seed)
    nxt = evolve(base, seed=args.seed + 1)
    p1 = write_accounts(base, out / f"accounts_fy{args.year}.csv")
    p2 = write_accounts(nxt, out / f"accounts_fy{args.year + 1}.csv")
    print(f"[ok] {len(base)} contas -> {p1}")
    print(f"[ok] {len(nxt)} contas -> {p2}")
    return 0


def cmd_assign(args: argparse.Namespace) -> int:
    with open(args.rules, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    plan = parse_plan(raw)
    accounts = load_accounts(args.accounts)
    previous = load_snapshot(args.previous).owners if args.previous else None
    assignments = assign(plan, accounts, previous_owners=previous)
    snap = build_snapshot(raw, assignments)
    path = save_snapshot(snap, args.out)
    print(f"[ok] plano {snap.plan_id} (hash {snap.plan_hash}) com {len(assignments)} contas -> {path}")
    if args.csv:
        print(f"[ok] CSV -> {export_assignments_csv(snap, args.csv)}")
    _print_loads(assignments)
    return 0


def cmd_summary(args: argparse.Namespace) -> int:
    snap = load_snapshot(args.snapshot)
    print(f"Plano {snap.plan_id} | FY{snap.fiscal_year} | hash {snap.plan_hash} | {len(snap.assignments)} contas")
    _print_loads(snap.assignments)
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    d = diff_plans(load_snapshot(args.old), load_snapshot(args.new))
    md = render_markdown(d, top=args.top)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(md, encoding="utf-8")
        print(f"[ok] relatório -> {args.out}")
    else:
        print(md)
    if args.csv:
        print(f"[ok] CSV de mudanças -> {export_changes_csv(d, args.csv)}")
    return 0


def _print_loads(assignments) -> None:
    loads = rep_loads(assignments)
    print(f"{'vendedor':<10} {'contas':>7} {'potencial':>14}")
    for rep, v in sorted(loads.items()):
        print(f"{rep:<10} {int(v['accounts']):>7} {v['potential']:>14,.0f}")


def _positive_int(text: str) -> int:
    """Tipo do argparse para --n e --top.

    Sem isto, `--n 0` derrubava o `generate-data` com traceback (max() de base vazia em
    `evolve`) e `--top -3` cortava silenciosamente as 3 últimas linhas da tabela do diff.
    """
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{text}' não é um número inteiro") from None
    if value < 1:
        raise argparse.ArgumentTypeError(f"deve ser um inteiro positivo (recebeu {value})")
    return value


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="gte", description="GTM Territory Engine")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    g = sub.add_parser("generate-data", help="gera bases sintéticas para o ano N e N+1")
    g.add_argument("--n", type=_positive_int, default=600, help="nº de contas do ano N (>= 1)")
    g.add_argument("--seed", type=int, default=42)
    g.add_argument("--year", type=int, default=2026)
    g.add_argument("--out", default="data")
    g.set_defaults(func=cmd_generate)

    a = sub.add_parser("assign", help="executa um plano (YAML) sobre uma base de contas")
    a.add_argument("--rules", required=True)
    a.add_argument("--accounts", required=True)
    a.add_argument("--out", required=True, help="caminho do snapshot JSON")
    a.add_argument("--previous", help="snapshot anterior (mantém donos quando possível)")
    a.add_argument("--csv", help="exporta atribuições em CSV")
    a.set_defaults(func=cmd_assign)

    s = sub.add_parser("summary", help="resumo de carga de um snapshot")
    s.add_argument("snapshot")
    s.set_defaults(func=cmd_summary)

    d = sub.add_parser("diff", help="compara dois snapshots de plano")
    d.add_argument("old")
    d.add_argument("new")
    d.add_argument("--out", help="salva relatório Markdown")
    d.add_argument("--csv", help="exporta mudanças em CSV")
    d.add_argument("--top", type=_positive_int, default=20, help="linhas da tabela de maiores movimentações (>= 1)")
    d.set_defaults(func=cmd_diff)
    return p


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
