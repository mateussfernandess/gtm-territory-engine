"""Seção `balance` do plano: chaves desconhecidas e `sticky` não booleano."""
import pytest

from territory_engine.models import BalanceConfig
from territory_engine.rules import PlanValidationError, parse_plan


@pytest.mark.parametrize("balance, trecho", [
    ({"metric": "potential", "tolernce": 0.3}, "tolernce"),   # erro de digitação: antes, TypeError
    ({"sticky": "false"}, "sticky"),                          # texto entre aspas: antes, ligava o sticky
    ({"sticky": 0}, "sticky"),
    (["metric", "potential"], "mapeamento"),                  # lista no lugar do mapeamento
])
def test_balance_invalido_vira_erro_de_validacao(raw_plan, balance, trecho):
    raw_plan["balance"] = balance
    with pytest.raises(PlanValidationError) as exc:
        parse_plan(raw_plan)
    assert trecho in str(exc.value)


def test_balance_valido_e_padrao(raw_plan):
    assert parse_plan(raw_plan).balance == BalanceConfig(metric="potential", tolerance=0.1, sticky=True)
    raw_plan["balance"] = {"sticky": False}
    assert parse_plan(raw_plan).balance.sticky is False
    for vazio in (None, {}):
        raw_plan["balance"] = vazio
        assert parse_plan(raw_plan).balance == BalanceConfig()
    del raw_plan["balance"]
    assert parse_plan(raw_plan).balance == BalanceConfig()
