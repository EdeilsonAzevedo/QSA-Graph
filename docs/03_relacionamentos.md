# Relacionamentos entre Tabelas

## Modelo de Dados

A entidade central é **EMPRESAS** (uma linha por CNPJ básico). Tanto **ESTABELECIMENTOS** quanto **SOCIOS** se ligam à empresa pelo `CNPJ_BASICO` — não há ligação direta entre Estabelecimentos e Socios.

```
                  ┌───────────────────────────┐
                  │         EMPRESAS          │
                  │───────────────────────────│
                  │ CNPJ_BASICO         (PK)  │
                  │ RAZAO_SOCIAL              │
                  │ NATUREZA_JURIDICA         │
                  │ CAPITAL_SOCIAL            │
                  │ PORTE                     │
                  └─────────────┬─────────────┘
                                │ CNPJ_BASICO
                ┌───────────────┴───────────────┐
                │                               │
                │ 1 : N                         │ 1 : N
                ▼                               ▼
   ┌─────────────────────┐         ┌──────────────────────────┐
   │  ESTABELECIMENTOS   │         │          SOCIOS          │
   │─────────────────────│         │  (tabela associativa)    │
   │ CNPJ_BASICO  (FK)   │         │──────────────────────────│
   │ CNPJ_ORDEM          │         │ CNPJ_BASICO        (FK)  │
   │ CNPJ_DV             │         │ NOME_SOCIO               │
   │ SITUACAO_CADASTRAL  │         │ CPF_CNPJ_SOCIO (masc.)   │
   │ CNAE_PRINCIPAL      │         │ QUALIFICACAO_SOCIO       │
   │ UF / MUNICIPIO      │         │ DATA_ENTRADA_SOCIEDADE   │
   └─────────────────────┘         └────────────┬─────────────┘
                                                │ N : 1
                                                ▼
                                    ┌──────────────────────────┐
                                    │    PESSOA (implícita)    │
                                    │──────────────────────────│
                                    │ NOME_SOCIO               │
                                    │ + CPF mascarado          │
                                    │ (ou CNPJ se sócio PJ)    │
                                    └──────────────────────────┘
```

**Cardinalidades efetivas:**

| Relação | Cardinalidade | Significado |
|---|---|---|
| `EMPRESAS` ↔ `ESTABELECIMENTOS` | **1 : N** | Uma empresa pode ter vários estabelecimentos (matriz + filiais), todos com o mesmo `CNPJ_BASICO` |
| `EMPRESAS` ↔ `PESSOA` (via `SOCIOS`) | **N : N** | Uma empresa tem vários sócios; uma pessoa pode ser sócia de várias empresas (é justamente esse padrão que revela grupos econômicos) |
| `ESTABELECIMENTOS` ↔ `SOCIOS` | **não há** | Sócios são da empresa, não de um estabelecimento específico |

> **Atenção**: a tabela `SOCIOS` é uma **tabela associativa** que materializa o relacionamento N:N entre `EMPRESAS` e `PESSOA`. A entidade `PESSOA` não existe como tabela própria — uma "mesma pessoa" só pode ser inferida via normalização de nome + casamento do CPF mascarado + faixa etária. Por isso, deduplicação de sócios é uma etapa explícita do pipeline (ver `04_qualidade_dados.md`).

### Tabelas auxiliares (lookup por código)

| Tabela | Coluna de origem | Tabela onde aparece |
|---|---|---|
| CNAE | `CNAE_FISCAL_PRINCIPAL` | Estabelecimentos |
| Naturezas | `NATUREZA_JURIDICA` | Empresas |
| Qualificacoes | `QUALIFICACAO_SOCIO` | Socios |
| Municipios | `MUNICIPIO` | Estabelecimentos |
| Paises | `PAIS` | Socios, Estabelecimentos |

---

## A Chave: CNPJ_BASICO

O CNPJ completo (14 dígitos) é composto por três partes:

```
CNPJ = CNPJ_BASICO (8) + CNPJ_ORDEM (4) + CNPJ_DV (2)
Ex:   12.345.678         /0001            -90
```

- `CNPJ_BASICO` é a chave que liga **Empresas**, **Estabelecimentos** e **Socios**
- Uma empresa tem N estabelecimentos; todos compartilham o mesmo `CNPJ_BASICO`
- O QSA (Socios) está vinculado ao `CNPJ_BASICO` — ou seja, à empresa como um todo, e não a um estabelecimento específico

```python
# Montar CNPJ 14 dígitos a partir de Estabelecimentos
df_estab["CNPJ_14"] = (
    df_estab["CNPJ_BASICO"].str.zfill(8)
    + df_estab["CNPJ_ORDEM"].str.zfill(4)
    + df_estab["CNPJ_DV"].str.zfill(2)
)
```

---

## JOINs Úteis

### Enriquecer Socios com razão social da empresa

```python
df_socios_enriquecido = df_socios.merge(
    df_empresas[["CNPJ_BASICO", "RAZAO_SOCIAL"]],
    on="CNPJ_BASICO",
    how="left",
)
```

### Filtrar empresas ativas por UF

```python
cnpjs_ativos_sp = df_estab.query(
    "SITUACAO_CADASTRAL == '02' and UF == 'SP'"
)["CNPJ_BASICO"].unique()

df_socios_sp = df_socios[df_socios["CNPJ_BASICO"].isin(cnpjs_ativos_sp)]
```

### Resolver código de município para nome

```python
municipios = ler_tabela_auxiliar("Municipios.zip")  # {codigo: nome}
df_estab["MUNICIPIO_NOME"] = df_estab["MUNICIPIO"].map(municipios)
```

---

## Construindo o Grafo Bipartido (empresa ↔ pessoa)

O grafo é o insumo principal para detecção de grupos econômicos. Cada aresta conecta um `CNPJ_BASICO` a um `NOME_SOCIO` (ou CPF quando disponível).

```python
import networkx as nx

G = nx.Graph()

for _, row in df_socios.iterrows():
    empresa = row["CNPJ_BASICO"]
    pessoa  = row["NOME_SOCIO"].strip().upper()  # normalizar nome

    # nós com tipo para diferenciar no grafo
    G.add_node(empresa, tipo="empresa")
    G.add_node(pessoa,  tipo="pessoa")

    G.add_edge(empresa, pessoa,
               qualificacao=row["QUALIFICACAO_SOCIO"],
               data_entrada=row["DATA_ENTRADA_SOCIEDADE"])
```

### Projeção empresa-empresa (co-participação)

Duas empresas ficam conectadas quando compartilham pelo menos um sócio:

```python
from networkx.algorithms import bipartite

empresas = {n for n, d in G.nodes(data=True) if d["tipo"] == "empresa"}
G_empresas = bipartite.weighted_projected_graph(G, empresas)
# peso = número de sócios em comum
```

---

## Participação de PJ em PJ

Quando `IDENTIFICADOR_SOCIO == '1'`, o sócio é uma **pessoa jurídica**. Nesse caso, `CPF_CNPJ_SOCIO` contém um CNPJ (não mascarado).

Isso permite construir um grafo empresa-empresa direto (holding → subsidiária):

```python
pj_socios = df_socios[df_socios["IDENTIFICADOR_SOCIO"] == "1"].copy()

for _, row in pj_socios.iterrows():
    cnpj_holding    = row["CPF_CNPJ_SOCIO"].zfill(14)[:8]  # CNPJ_BASICO da holding
    cnpj_subsidiaria = row["CNPJ_BASICO"]
    G_holdings.add_edge(cnpj_holding, cnpj_subsidiaria, tipo="participacao_societaria")
```

Combinando o grafo PF e o grafo PJ é possível mapear grupos econômicos em múltiplas camadas.
