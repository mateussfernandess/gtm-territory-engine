import pytest

from territory_engine.cli import build_parser, main


@pytest.mark.parametrize(
    "argv",
    [
        ["generate-data", "--n", "0"],
        ["generate-data", "--n", "-5"],
        ["generate-data", "--n", "dez"],
        ["diff", "old.json", "new.json", "--top", "0"],
        ["diff", "old.json", "new.json", "--top", "-3"],
    ],
)
def test_rejects_non_positive_counts(argv, tmp_path, capsys):
    # Barrado no argparse (código 2), antes de gerar arquivo ou ler snapshot.
    with pytest.raises(SystemExit) as exc:
        main(argv + (["--out", str(tmp_path / "data")] if argv[0] == "generate-data" else []))
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "inteiro" in err
    assert not (tmp_path / "data").exists()


def test_accepts_positive_counts():
    args = build_parser().parse_args(["diff", "a.json", "b.json", "--top", "5"])
    assert args.top == 5
    assert build_parser().parse_args(["generate-data", "--n", "1"]).n == 1
    assert build_parser().parse_args(["generate-data"]).n == 600
    assert build_parser().parse_args(["diff", "a.json", "b.json"]).top == 20


def test_generate_single_account(tmp_path):
    assert main(["generate-data", "--n", "1", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "accounts_fy2026.csv").exists()
