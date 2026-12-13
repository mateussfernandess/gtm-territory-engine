# 🗺️ GTM Territory Engine

> Motor declarativo que atribui contas a **territórios** e **vendedores**, com **balanceamento de carga**, **versionamento de planos** (FY2026, FY2027, ...) e **relatório de diff** explicando quem mudou de dono, **por quê** e com **qual impacto**.

Todo planejamento de vendas (Go-To-Market) passa pela mesma pergunta todo ano: *"com as regras novas, quem fica com qual conta?"*. Esse projeto transforma isso em código: as regras ficam em YAML versionável, a atribuição é determinística e cada mudança entre planos vem com o motivo explicado.

> ⚠️ **Todos os dados são 100% sintéticos**, gerados por script com [Faker](https://faker.readthedocs.io/) (empresas fictícias, marcadas com `(ficticia)`). As regras de território, vendedores e números são inventados para demonstração.

---

## ✨ Funcionalidades

- 📜 **Regras declarativas em YAML**: condições por região, segmento (porte), setor, funcionários, receita e potencial; com **prioridade** (primeira regra que bate vence) e **fallback**.
- ✅ **Validação do plano**: territórios/vendedores inexistentes, regras duplicadas e campos desconhecidos são barrados antes de rodar.
- ⚖️ **Balanceamento de carga** dentro de cada território, por potencial ou por número de contas, respeitando a **capacidade** de cada vendedor (ex.: 0.5 para quem está em ramp-up).
- 🧲 **Continuidade de relacionamento (sticky)**: ao rodar um plano novo informando o anterior, o motor mantém o dono atual enquanto a carga dele estiver dentro da tolerância.
- 🗂️ **Snapshots versionados** em JSON, com hash da configuração usada, e exportação em CSV.
- 🔍 **Diff entre versões** com classificação do motivo de cada movimentação:

| Motivo | Quando acontece |
|---|---|
| `new_account` | conta nova na base |
| `removed_account` | conta saiu da base (churn) |
| `rules_changed` | as regras mudaram (ex.: novo território, corte de porte diferente) |
| `account_profile_changed` | a própria conta mudou (cresceu de porte, mudou de região...) |
| `rep_departed` | o dono anterior saiu do território/plano |
| `rebalanced` | mesma regra e território, mas a carga foi redistribuída |

A distinção entre `rules_changed` e `account_profile_changed` é feita por **contrafactual**: o motor reavalia a conta *com o perfil novo* usando as *regras antigas* (que ficam guardadas no snapshot). Se ela já sairia do território só pelo perfil, o motivo é o perfil; caso contrário, foram as regras.

---

## 🏗️ Arquitetura

```mermaid
flowchart LR
    subgraph Entradas
        Y1[plan_fy2026.yaml]
        Y2[plan_fy2027.yaml]
        G[synthetic.py<br/>Faker] --> C1[(accounts_fy2026.csv)]
        G --> C2[(accounts_fy2027.csv)]
    end

    subgraph Engine[territory_engine]
        R[rules.py<br/>parse + validação + match] --> E1[engine.py<br/>1. roteia p/ território]
        E1 --> E2[engine.py<br/>2. balanceia entre vendedores<br/>capacidade + sticky]
        E2 --> S[snapshot.py<br/>JSON versionado + hash]
        S --> D[diff.py<br/>motivo + impacto]
    end

    Y1 --> R
    Y2 --> R
    C1 --> E1
    C2 --> E1
    S -. donos anteriores .-> E2
    S --> O1[plans/FY20xx.json / .csv]
    D --> O2[reports/diff.md / .csv]
    CLI[cli.py — gte] --- Engine
```

Fluxo de uma atribuição:

1. **Roteamento**: cada conta é avaliada pelas regras em ordem de `priority`; a primeira que bate define o território (sem match → `fallback`).
2. **Balanceamento**: em cada território, calcula a carga-alvo de cada vendedor (`total × capacidade / soma das capacidades`). Se houver plano anterior, mantém o dono atual até `alvo × (1 + tolerance)`; o restante é distribuído de forma gulosa (maior conta primeiro → vendedor com menor carga relativa).
3. **Snapshot**: salva atribuições, perfil da conta no momento e a configuração completa do plano.
4. **Diff**: compara dois snapshots e classifica cada mudança.

---

## 🚀 Como rodar

Pré-requisito: Python 3.10+.

```bash
# 1. Clonar e entrar na pasta
git clone https://github.com/mateussfernandess/gtm-territory-engine.git
cd gtm-territory-engine

# 2. Criar e ativar o ambiente virtual
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
source .venv/bin/activate

# 3. Instalar o pacote (com dependências de teste)
pip install -e ".[dev]"

# 4. Gerar dados sintéticos (600 contas em FY2026 + evolução para FY2027)
gte generate-data --n 600 --seed 42 --out data

# 5. Rodar o plano FY2026
gte assign --rules config/plan_fy2026.yaml --accounts data/accounts_fy2026.csv \
           --out plans/FY2026.json --csv plans/FY2026.csv

# 6. Rodar o plano FY2027 preservando donos do FY2026 quando possível
gte assign --rules config/plan_fy2027.yaml --accounts data/accounts_fy2027.csv \
           --previous plans/FY2026.json --out plans/FY2027.json --csv plans/FY2027.csv

# 7. Gerar o relatório de diff
gte diff plans/FY2026.json plans/FY2027.json \
         --out reports/diff_FY2026_FY2027.md --csv reports/diff_FY2026_FY2027.csv

# 8. Rodar os testes
pytest
```

Também funciona via `python -m territory_engine <comando>`. Use `gte summary plans/FY2027.json` para ver a carga por vendedor de um snapshot.

Erros de entrada (arquivo inexistente, YAML ou JSON malformado, plano inválido, CSV de contas com coluna faltando ou valor não numérico) saem com **código 2** e uma linha `erro: ...` no stderr, indicando o arquivo e, no CSV, a linha.

### Exemplo de saída (trecho do relatório)

| Motivo | Descrição | Contas | Potencial |
|---|---|---:|---:|
| `new_account` | Conta nova na base | 48 | 45,171,048 |
| `removed_account` | Conta saiu da base | 41 | 94,252,580 |
| `rules_changed` | Regras de território mudaram | 52 | 98,313,234 |
| `account_profile_changed` | Perfil da conta mudou (porte/região/setor) | 34 | 110,401,917 |
| `rep_departed` | Vendedor anterior saiu do território | 9 | 81,613,423 |
| `rebalanced` | Rebalanceamento de carga no território | 94 | 7,257,756 |

O relatório completo está em [`reports/diff_FY2026_FY2027.md`](reports/diff_FY2026_FY2027.md).

---

## 📜 Escrevendo regras

```yaml
plan: FY2027
fiscal_year: 2027

balance:
  metric: potential   # potential | accounts
  tolerance: 0.15     # folga antes de tirar conta do dono atual
  sticky: true

reps:
  - {id: ALFA, name: "Vendedor Alfa"}
  - {id: LIMA, name: "Vendedor Lima", capacity: 0.5}

territories:
  - {id: ENT-SE-S, name: "Enterprise Sudeste + Sul", reps: [ALFA]}
  - {id: SMB-NACIONAL, name: "SMB Nacional", reps: [LIMA]}

rules:
  - id: ent-se-s
    priority: 20                       # menor = avaliada antes
    territory: ENT-SE-S
    when:
      segment: Enterprise              # valor único -> igualdade
      region: [Sudeste, Sul]           # lista -> pertence a
      employees: {min: 1000, max: 50000}  # faixa -> min inclusivo, max exclusivo

fallback: SMB-NACIONAL
```

Campos disponíveis em `when`: `region`, `segment`, `industry`, `employees`, `annual_revenue`, `potential`.
Segmento (genérico): `SMB` < 100 funcionários ≤ `MidMarket` < 1000 ≤ `Enterprise`.

---

## 📁 Estrutura de pastas

```
gtm-territory-engine/
├── config/
│   ├── plan_fy2026.yaml        # plano fictício do ano 1
│   └── plan_fy2027.yaml        # plano fictício do ano 2 (com mudanças comentadas)
├── data/                       # bases sintéticas geradas por script (CSV)
├── plans/                      # snapshots (JSON ignorado no git; CSVs de exemplo versionados)
├── reports/                    # relatórios de diff (Markdown + CSV)
├── src/territory_engine/
│   ├── models.py               # Account, Rep, Territory, Rule, PlanConfig, Assignment
│   ├── rules.py                # leitura/validação do YAML e matching de regras
│   ├── engine.py               # roteamento + balanceamento de carga
│   ├── snapshot.py             # versionamento de planos (JSON/CSV)
│   ├── diff.py                 # diff entre planos, motivos e impacto
│   ├── synthetic.py            # gerador de dados fictícios (Faker)
│   └── cli.py                  # CLI `gte`
├── tests/                      # pytest
├── pyproject.toml
└── LICENSE
```

---

## 🧭 Próximos passos

- [ ] Regras com condições compostas (`any_of` / `not`) e listas de contas nomeadas (overrides manuais).
- [ ] Balanceamento multiobjetivo (potencial + nº de contas + distância geográfica) via programação linear.
- [ ] Limite de movimentação por vendedor (ex.: no máximo X% da carteira muda por ano).
- [ ] Simulação "what-if": comparar dois rascunhos de regras sem gerar snapshot oficial.
- [ ] Dashboard (Streamlit) com mapa de territórios e o diff interativo.
- [ ] Persistência dos snapshots em banco (SQLite/DuckDB) e CI no GitHub Actions.

---

## 📄 Licença

[MIT](LICENSE) © 2026 Mateus Fernandes
