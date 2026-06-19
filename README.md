# 🕸️ QSA Graph — Identificação de Grupos Econômicos (CNPJ / QSA)

Identificação de **grupos societários e redes de relacionamento** a partir da base aberta de
CNPJ/QSA da Receita Federal, com foco em **risco de crédito**: distinguir grupos econômicos
efetivos de "ligações fracas" (contador em comum, sócio minoritário passivo) e medir a exposição
consolidada de um tomador ao seu grupo.

> Projeto desenvolvido no contexto de um desafio de *Soluções Matemáticas para Problemas
> Industriais* (caso Stone). Combina análise exploratória em grafos, detecção de comunidades e
> uma **plataforma interativa (Dash)** para investigação.

---

## 🎯 O problema

A ligação societária nem sempre indica unidade econômica real. Um banco pode emprestar para
várias empresas "diferentes" sem perceber que, na prática, está exposto a **um único grupo** —
risco de **contágio**, **concentração**, **alavancagem oculta** e **fraude** (empresa "limpa"
captando crédito desviado para empresas insolventes do mesmo grupo).

O desafio: um modelo que **separe grupos efetivos de coincidências administrativas**.

## 🧠 Abordagem

**1. Grafo a partir do QSA** — nó *empresa* (CNPJ básico) e nó *pessoa* (nome normalizado + CPF
mascarado). Aresta sócio → empresa. Sócio PJ vira aresta empresa→empresa (holding → controlada).
Representação **codificada em inteiros** (factorize + arrays NumPy) para caber ~13M nós / 9,4M
arestas em RAM modesta.

**2. Força de vínculo (projeção empresa↔empresa).** Duas empresas se ligam pela raridade dos
sócios em comum — *peso de colaboração de Newman*:

```
peso(A,B) = Σ_p  w_papel(p,A) · w_papel(p,B) · 1/(grau(p) − 1)
```

Um sócio exclusivo de 2 empresas vale ~1; um contador-hub de 500 empresas vale ~0 e **some
sozinho**. O mesmo corte de grau filtra ruído e segura a RAM (evita a explosão da projeção).

**3. Detecção de grupos.** Componentes conexas (union-find) e detecção de comunidades:
**Louvain** (escala única) vs **Markov Stability** (varredura multiescala via PyGenStability),
com refinamento recursivo por tamanho.

**4. Enriquecimento.** `empresas.csv` (capital social, natureza, porte) e `estabelecimentos.csv`
(**situação cadastral / distress**, CNAE, idade, endereço) para validar grupos e pontuar saúde.

### Fundamentação
- **CADE (2022)** — *Metodologia para Identificação Automática de Grupos Econômicos* (DOC 004/2022): grupos via grafo do QSA.
- **Newman (2001)** — projeção bipartida ponderada (`collaboration_weighted_projected_graph`).
- **Vitali, Glattfelder & Battiston (2011)** — *The Network of Global Corporate Control* (PLoS ONE).
- **Blondel et al. (2008)** — Louvain; **Delvenne, Yaliraki & Barahona (2010)** — Markov Stability.

---

## 🖥️ A plataforma (Dash + Cytoscape)

`src/app_grupos.py` — duas telas:

- **Grupos econômicos** — busca um CNPJ, mostra o grupo (componente), colore por **subgrupo**
  (Louvain/Markov) ou por **situação cadastral**, identifica em qual subgrupo o CNPJ cai e permite
  isolá-lo. Painel direito com metadados (capital, donos, empresas relacionadas) e **resumo de
  saúde do grupo** (% baixadas/inaptas, capital somado, nicho/CNAE, criação sincronizada).
- **Conexões (base original)** — ego-rede no grafo bipartido empresa↔sócio, **profundidade 1–10**,
  com corte de hub; clicar num nó abre o painel de metadados (navegável).

`src/app_dash.py` — explorador incremental do grafo bipartido (clique-para-expandir).

> 📸 Adicione screenshots/GIF em `docs/img/` e referencie aqui.

---

## 📂 Estrutura

```
.
├── src/
│   ├── redesocios.py     # núcleo: IO, grafo codificado, componentes, projeção EE, ingestão
│   ├── app_grupos.py     # dashboard de grupos econômicos (2 telas)
│   └── app_dash.py       # explorador bipartido incremental
├── 01..12_*.ipynb        # análise exploratória (pipeline: dados → grafo → rede → grupos → viz)
├── _legado/              # notebooks/scripts iniciais (histórico do desenvolvimento)
├── ingerir_estab.py      # ingestão chunked do estabelecimentos.csv (6 GB) → cache compacto
├── docs/                 # enunciado + dicionário de dados (estrutura, relacionamentos, qualidade)
└── dados/                # tabelas auxiliares + AMOSTRAS (*_amostra.csv); dados completos via RF
```

### Notebooks (pipeline)
`01` dados & qualidade · `02` construção do grafo · `03` análise da rede · `04` força de vínculo
· `05` visualização e casos · `06` componentes · `07` distribuição de grau · `08` nomes/CPF
· `09` qualificação, pesos e poda · `10` rede por grupo · `11` rede empresa↔empresa ponderada
· `12` Louvain × Markov Stability.

## 🚀 Como rodar

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

**Dados.** O repositório inclui só **amostras** (`dados/*_amostra.csv`) e as tabelas auxiliares —
os CSVs completos (centenas de MB a 6 GB) **não vão pro Git**. Para o pipeline completo, baixe da
Receita Federal (ver `docs/01_obtencao_dados.md`) e salve como `dados/socios.csv`,
`dados/empresas.csv`, `dados/estabelecimentos.csv`.

**Pipeline.** Rode os notebooks na ordem (a partir da raiz do repo). O `02` gera o cache do grafo
em `grafo_cache/`; o `11` gera a rede empresa↔empresa; o `12` compara Louvain × Markov Stability.

**Dashboard.**
```bash
python ingerir_estab.py          # opcional: gera cache de situação/CNAE (lê o CSV de 6 GB 1×)
python src/app_grupos.py         # http://localhost:8050
```

## ⚠️ Limitações (honestas)
- **CPF mascarado** (6 dígitos): identidade de PF é heurística — homônimos colapsam, grafias
  diferentes se separam. **A fronteira de um grupo é hipótese, não fato.**
- **Recorte parcial** da base (partições `0`): tamanhos e capital somado são **limites inferiores**.
- O grafo mostra **estrutura, não saúde nem fluxo de dinheiro** — capital social é declarado.
  Sinais de distress (situação cadastral) ajudam, mas o ideal seria fundir com dados internos
  (inadimplência, fluxo intercompany).

## 🛠️ Stack
Python · pandas · NumPy · NetworkX · SciPy · scikit-learn · PyGenStability · Dash · dash-cytoscape · Matplotlib

---

*Dados públicos: Receita Federal — Cadastro Nacional da Pessoa Jurídica (dados abertos).*
