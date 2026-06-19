"""Núcleo reutilizável do projeto Rede de Sócios.

Centraliza toda a lógica do grafo empresa↔sócio para que os notebooks (01–05) fiquem
finos e focados em narrativa/resultados. Importado nos notebooks com:

    import sys; sys.path.insert(0, "src")
    import redesocios as rds

Modelagem (grafo heterogêneo direcionado):
  - Nó EMPRESA = CNPJ básico (8 díg).  ID: ``PJ:12345678``
  - Nó PESSOA  = nome normalizado + CPF mascarado (6 díg).  ID: ``PF:joao silva|349729``
  - Aresta (sócio) -> (empresa), com qualificação / data de entrada / tipo.
  - Sócio PJ (IDENTIFICADOR_SOCIO == '1'): CPF_CNPJ_SOCIO traz o CNPJ completo (14 díg);
    os 8 primeiros viram nó EMPRESA → aresta empresa→empresa (holding→controlada).

Persistência: o grafo é guardado **codificado em inteiros** em ``grafo_cache/`` (compacto,
seguro para ~7,5 GB de RAM, recarrega em ~2–3s) em vez de reconstruir do CSV (~76s).
"""
import json
import time
import unicodedata
from collections import deque
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

try:
    import networkx as nx
except ImportError:  # networkx só é necessário em expandir()
    nx = None

# --------------------------------------------------------------------------- #
# Constantes
# --------------------------------------------------------------------------- #
DADOS = Path("dados")
CACHE = Path("grafo_cache")

COLUNAS_SOCIOS = [
    "CNPJ_BASICO", "IDENTIFICADOR_SOCIO", "NOME_SOCIO", "CPF_CNPJ_SOCIO",
    "QUALIFICACAO_SOCIO", "DATA_ENTRADA_SOCIEDADE", "PAIS", "REPRESENTANTE_LEGAL",
    "NOME_REPRESENTANTE", "QUALIFICACAO_REPRESENTANTE_LEGAL", "FAIXA_ETARIA",
]
COLUNAS_EMPRESAS = [
    "CNPJ_BASICO", "RAZAO_SOCIAL", "NATUREZA_JURIDICA", "QUALIFICACAO_RESPONSAVEL",
    "CAPITAL_SOCIAL", "PORTE_EMPRESA", "ENTE_FEDERATIVO_RESPONSAVEL",
]
TIPO_SOCIO = {"1": "PJ", "2": "PF", "3": "Estrangeiro"}


# --------------------------------------------------------------------------- #
# IO — leitura dos CSVs da Receita (sempre sep=';', latin1, sem header, str)
# --------------------------------------------------------------------------- #
def ler_csv(nome, colunas, dados=DADOS):
    t0 = time.perf_counter()
    df = pd.read_csv(dados / nome, sep=";", encoding="latin1", header=None,
                     names=colunas, dtype=str, na_filter=False)
    print(f"{nome}: {len(df):,} linhas em {time.perf_counter()-t0:.1f}s")
    return df


def ler_lookup(nome, dados=DADOS):
    """Tabela auxiliar CODIGO;DESCRICAO -> dict."""
    d = pd.read_csv(dados / nome, sep=";", encoding="latin1", header=None,
                    names=["COD", "DESC"], dtype=str, na_filter=False)
    return dict(zip(d["COD"], d["DESC"]))


# --------------------------------------------------------------------------- #
# Normalização e IDs dos nós
# --------------------------------------------------------------------------- #
def norm_nome(s: str) -> str:
    """Maiúsculas, sem acento, espaços colapsados."""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return " ".join(s.upper().split())


def cpf_masc(s: str) -> str:
    """6 dígitos visíveis do CPF mascarado ('***349729**' -> '349729'); '' se não houver."""
    d = "".join(c for c in s if c.isdigit())
    return d if len(d) == 6 else ""


def id_empresa(cnpj_basico: str) -> str:
    return "PJ:" + cnpj_basico.zfill(8)


def id_pessoa(nome: str, cpf_mascarado: str) -> str:
    return "PF:" + norm_nome(nome) + "|" + cpf_mascarado


def derivar_ids(socios: pd.DataFrame) -> pd.DataFrame:
    """Adiciona as colunas ``socio_id`` e ``empresa_id`` (vetorizado) e remove auto-laços.

    - ``empresa_id`` vem sempre de CNPJ_BASICO.
    - ``socio_id``: PJ ('1') usa o CNPJ básico do sócio; PF/estrangeiro usa nome+cpf mascarado.
    """
    socios = socios.copy()
    socios["empresa_id"] = "PJ:" + socios["CNPJ_BASICO"].str.zfill(8)

    eh_pj = socios["IDENTIFICADOR_SOCIO"] == "1"
    socio_pj = "PJ:" + socios["CPF_CNPJ_SOCIO"].str.zfill(14).str[:8]
    nome_n = socios["NOME_SOCIO"].map(norm_nome)
    cpf_n = socios["CPF_CNPJ_SOCIO"].str.replace(r"\D", "", regex=True)
    cpf_n = cpf_n.where(cpf_n.str.len() == 6, "")
    socio_pf = "PF:" + nome_n + "|" + cpf_n
    socios["socio_id"] = socio_pj.where(eh_pj, socio_pf)

    return socios[socios["socio_id"] != socios["empresa_id"]]


# --------------------------------------------------------------------------- #
# Componentes conexas (union-find sobre códigos inteiros) — leve e reutilizável
# --------------------------------------------------------------------------- #
def rotular_componentes(src, dst, n) -> np.ndarray:
    """Union-find sobre as arestas (códigos int) -> array ``comp`` com o id de
    componente (0..k-1) de cada um dos ``n`` nós. Reusado para recomputar grupos
    com subconjuntos de arestas (ex.: filtrando vínculos fracos no notebook 04)."""
    parent = list(range(n))

    def find(x):
        r = x
        while parent[r] != r:
            r = parent[r]
        while parent[x] != r:
            parent[x], x = r, parent[x]
        return r

    for a, b in zip(np.asarray(src).tolist(), np.asarray(dst).tolist()):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
    raiz = np.fromiter((find(i) for i in range(n)), dtype=np.int32, count=n)
    return pd.factorize(raiz)[0].astype(np.int32)


# --------------------------------------------------------------------------- #
# Persistência — construir e gravar o cache codificado em inteiros
# --------------------------------------------------------------------------- #
def salvar_grafo(socios: pd.DataFrame, qualificacoes: dict, destino=CACHE,
                 empresas_csv="empresas.csv", dados=DADOS):
    """Codifica os nós em int32 e grava ``destino/`` (arestas.npz, nos.pkl, meta.json).

    Espera ``socios`` já com socio_id/empresa_id (ver :func:`derivar_ids`). Usa pouca RAM:
    não materializa dicionários de string de ~13M nós.
    """
    destino = Path(destino)
    destino.mkdir(exist_ok=True)
    sid = socios["socio_id"].to_numpy()
    eid = socios["empresa_id"].to_numpy()
    ident = socios["IDENTIFICADOR_SOCIO"].to_numpy()

    # atributos de aresta, compactos
    ident_code = np.where(ident == "1", 1, np.where(ident == "2", 2, 3)).astype(np.int8)
    qual_code = pd.to_numeric(socios["QUALIFICACAO_SOCIO"], errors="coerce").fillna(0).astype(np.int16).to_numpy()
    data_code = pd.to_numeric(socios["DATA_ENTRADA_SOCIEDADE"], errors="coerce").fillna(0).astype(np.int32).to_numpy()
    nome_socio = socios["NOME_SOCIO"].to_numpy()

    # namespace de códigos compartilhado entre sócios e empresas
    cats = pd.Index(pd.unique(np.concatenate([sid, eid])))
    dt = pd.CategoricalDtype(categories=cats)
    src = pd.Categorical(sid, dtype=dt).codes.astype(np.int32)
    dst = pd.Categorical(eid, dtype=dt).codes.astype(np.int32)
    nodes = cats.to_numpy()
    n = len(nodes)
    tipo_pj = pd.Index(nodes).str.startswith("PJ:")

    # rótulo: nome do sócio (1ª ocorrência); empresas -> razão social, se disponível
    rotulo = np.array(nodes, dtype=object)
    dfn = pd.DataFrame({"code": src, "nome": nome_socio}).drop_duplicates("code")
    rotulo[dfn["code"].to_numpy()] = dfn["nome"].to_numpy()
    try:
        emp = ler_csv(empresas_csv, COLUNAS_EMPRESAS, dados=dados)
        razao_id = ("PJ:" + emp["CNPJ_BASICO"].str.zfill(8)).to_numpy()
        pos = pd.Index(nodes).get_indexer(razao_id)
        ok = pos >= 0
        rotulo[pos[ok]] = emp["RAZAO_SOCIAL"].to_numpy()[ok]
        cobertura = int(ok.sum())
        del emp
    except FileNotFoundError:
        cobertura = 0
        print(f"{empresas_csv} ausente — empresas ficam com rótulo = CNPJ")

    comp = rotular_componentes(src, dst, n)                # ids de componente 0..k-1
    grau = np.bincount(src, minlength=n).astype(np.int32)  # nº de empresas em que o nó é sócio

    np.savez(destino / "arestas.npz", src=src, dst=dst,
             ident=ident_code, qual=qual_code, data=data_code)
    pd.DataFrame({"node": nodes, "tipo": pd.Categorical(np.where(tipo_pj, "PJ", "PF")),
                  "rotulo": rotulo, "comp": comp, "grau": grau}).to_pickle(destino / "nos.pkl")
    meta = {
        "construido_em": time.strftime("%Y-%m-%d %H:%M:%S"),
        "fonte": f"{dados}/socios.csv (+ {empresas_csv} p/ razão social)",
        "n_nos": int(n), "n_pj": int(tipo_pj.sum()), "n_pf": int((~tipo_pj).sum()),
        "n_arestas": int(len(src)), "n_componentes": int(comp.max()) + 1,
        "empresas_com_razao": cobertura,
        "qualificacoes": qualificacoes,
    }
    (destino / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f"cache salvo em {destino}/  ({n:,} nós, {len(src):,} arestas, "
          f"{meta['n_componentes']:,} componentes)")
    return meta


# --------------------------------------------------------------------------- #
# Carregar o cache + engine de consulta
# --------------------------------------------------------------------------- #
def _csr(chave, valor, n):
    """Índice CSR: para cada nó dá a fatia dos vizinhos. Retorna (indptr, valores, ids_aresta)."""
    ordem = np.argsort(chave, kind="stable")
    indptr = np.searchsorted(chave[ordem], np.arange(n + 1)).astype(np.int64)
    return indptr, valor[ordem], ordem


def carregar_grafo(origem=CACHE) -> SimpleNamespace:
    """Caminho rápido (~2–3s): lê o cache e monta a adjacência bidirecional em arrays.

    Retorna um ``SimpleNamespace g`` com: nodes, idx, tipo_pj, rotulo, comp, grau,
    src, dst, ident, qual, data, índices CSR (indptr_out/eid_out, indptr_in/eid_in),
    qual_desc (mapa código→descrição) e meta.
    """
    origem = Path(origem)
    z = np.load(origem / "arestas.npz")
    src, dst = z["src"], z["dst"]
    nos = pd.read_pickle(origem / "nos.pkl")
    meta = json.loads((origem / "meta.json").read_text())
    n = len(nos)
    indptr_out, _, eid_out = _csr(src, dst, n)   # nó como SÓCIO  -> empresas
    indptr_in, _, eid_in = _csr(dst, src, n)     # nó como EMPRESA -> sócios
    qd = {}
    for k, v in meta.get("qualificacoes", {}).items():
        try:
            qd[int(k)] = v
        except ValueError:
            pass
    return SimpleNamespace(
        nodes=nos["node"].to_numpy(), idx=pd.Index(nos["node"]),
        tipo_pj=(nos["tipo"].to_numpy() == "PJ"),
        rotulo=nos["rotulo"].to_numpy(), comp=nos["comp"].to_numpy(),
        grau=nos["grau"].to_numpy(),
        src=src, dst=dst, ident=z["ident"], qual=z["qual"], data=z["data"],
        indptr_out=indptr_out, eid_out=eid_out,
        indptr_in=indptr_in, eid_in=eid_in,
        qual_desc=qd, meta=meta, n=n)


def label_no(g, code) -> str:
    return str(g.rotulo[code])


def id_para_codigo(g, seed) -> int:
    """Resolve um ID de nó ('PJ:...'/'PF:...') ou um CNPJ cru para o código inteiro."""
    if not (seed.startswith("PJ:") or seed.startswith("PF:")):
        seed = "PJ:" + seed.zfill(8)
    loc = int(g.idx.get_indexer([seed])[0])
    if loc < 0:
        raise KeyError(f"nó não encontrado: {seed}")
    return loc


def expandir(g, seed, profundidade=2, max_grau=200):
    """BFS bidirecional sobre o cache -> nx.DiGraph pequeno (a ego-network do nó).

    Nós do subgrafo = códigos inteiros; rótulo legível em ``label``. ``max_grau`` corta hubs
    (ex.: contador sócio de milhares de MEIs) que explodiriam o subgrafo.
    """
    if nx is None:
        raise ImportError("networkx é necessário para expandir()")
    c0 = id_para_codigo(g, seed)
    G = nx.DiGraph()
    vis, fila = {c0}, deque([(c0, 0)])

    def _add(c, d):
        G.add_node(int(c), tipo="PJ" if g.tipo_pj[c] else "PF",
                   label=label_no(g, c), dist=d)

    _add(c0, 0)
    while fila:
        c, d = fila.popleft()
        if d >= profundidade:
            continue
        e_out = g.eid_out[g.indptr_out[c]:g.indptr_out[c + 1]]   # c é sócio
        e_in = g.eid_in[g.indptr_in[c]:g.indptr_in[c + 1]]       # c é empresa
        incid = np.concatenate([e_out, e_in])
        if incid.size > max_grau:
            G.nodes[int(c)]["hub"] = int(incid.size)             # marca e não expande
            continue
        for e in incid.tolist():
            s, t = int(g.src[e]), int(g.dst[e])
            G.add_edge(s, t,
                       qualificacao=g.qual_desc.get(int(g.qual[e]), str(int(g.qual[e]))),
                       data_entrada=int(g.data[e]),
                       tipo_socio=TIPO_SOCIO.get(str(int(g.ident[e])), str(int(g.ident[e]))))
            for v in (s, t):
                if v not in vis:
                    vis.add(v)
                    _add(v, d + 1)
                    fila.append((v, d + 1))
    return G


# --------------------------------------------------------------------------- #
# Projeção empresa↔empresa ponderada (força de vínculo)
# --------------------------------------------------------------------------- #
# peso(A,B) = Σ_p  w_papel(p,A) · w_papel(p,B) · especificidade(p)
#   w_papel       : peso do papel do sócio p (qualificação → grupo → peso).
#   especificidade: raridade do conector = peso de colaboração de Newman 1/(grau-1)
#                   (variante Adamic-Adar 1/log(grau)). Conector-hub → especificidade≈0.
# É a projeção bipartida ponderada (cf. Newman 2001) com um corte de grau K que
# filtra ruído E segura a RAM (um hub de grau 500 geraria 125k pares — descartado
# porque sua especificidade já tende a zero). Ref.: CADE DOC 004/2022 (grupos via
# grafo do QSA), Vitali et al. 2011 (rede de controle societário).
def peso_papel_por_qual(grupos: dict, pesos: dict, padrao=0.0, maxq=None) -> np.ndarray:
    """Array indexado por código de qualificação → peso do papel (via grupo).

    ``grupos``: {nome_grupo: [códigos de qualificação]}; ``pesos``: {nome_grupo: peso}.
    Para a versão puramente estrutural (peso = Σ especificidade), passe ``pesos`` com
    todos = 1.0 e ``padrao=1.0``.
    """
    cod2peso = {int(c): pesos[gn] for gn, cods in grupos.items() for c in cods if gn in pesos}
    m = int(maxq if maxq is not None else (max(cod2peso) if cod2peso else 0))
    tab = np.full(m + 1, padrao, dtype=np.float32)
    for c, p in cod2peso.items():
        if 0 <= c <= m:
            tab[c] = p
    return tab


def construir_rede_ee(g, grupos: dict, pesos: dict, K=10, especificidade="newman",
                      padrao_papel=0.0, verbose=True) -> pd.DataFrame:
    """Constrói a rede empresa↔empresa ponderada -> DataFrame ``(a, b, peso)`` (a<b, códigos int).

    Só conectores informativos entram: grau (nº de empresas do sócio) em ``[2, K]`` e
    ``w_papel > 0``. O corte ``K`` controla ruído×RAM. ``especificidade`` ∈
    {'newman' 1/(g-1), 'adamic' 1/log(g), 'inv' 1/g}.
    """
    tabp = peso_papel_por_qual(grupos, pesos, padrao_papel, maxq=int(g.qual.max()))
    rolew = tabp[g.qual]                       # peso do papel de cada aresta sócio→empresa
    grau_c = g.grau[g.src]                      # nº de empresas em que o sócio aparece
    keep = (grau_c >= 2) & (grau_c <= K) & (rolew > 0)
    conn = g.src[keep].astype(np.int32)
    emp = g.dst[keep].astype(np.int32)
    rw = rolew[keep].astype(np.float32)
    gc = grau_c[keep].astype(np.float64)
    if especificidade == "newman":
        spec = 1.0 / (gc - 1.0)
    elif especificidade == "adamic":
        spec = 1.0 / np.log(gc)
    else:
        spec = 1.0 / gc

    df = pd.DataFrame({"conn": conn, "emp": emp, "rw": rw, "spec": spec.astype(np.float32)})
    if verbose:
        tam = df.groupby("conn", sort=False).size()
        n_pares = int((tam * (tam - 1) // 2).sum())
        print(f"conectores 2..{K}: {df['conn'].nunique():,} | arestas bipartidas mantidas: "
              f"{len(df):,} | pares a gerar: {n_pares:,}")

    # self-join por conector: todo par de empresas que compartilha o conector p
    j = df.merge(df, on="conn")                # spec_x == spec_y (mesmo conn)
    j = j[j["emp_x"] < j["emp_y"]]
    j["w"] = j["rw_x"].to_numpy() * j["rw_y"].to_numpy() * j["spec_x"].to_numpy()
    ee = (j.groupby(["emp_x", "emp_y"], as_index=False, sort=False)["w"].sum()
            .rename(columns={"emp_x": "a", "emp_y": "b", "w": "peso"}))
    ee["a"] = ee["a"].astype(np.int32)
    ee["b"] = ee["b"].astype(np.int32)
    ee["peso"] = ee["peso"].astype(np.float32)
    if verbose:
        n_emp = pd.unique(np.concatenate([ee["a"].to_numpy(), ee["b"].to_numpy()])).size
        print(f"rede empresa↔empresa: {len(ee):,} arestas | {n_emp:,} empresas | "
              f"peso ∈ [{ee['peso'].min():.3f}, {ee['peso'].max():.2f}]")
    return ee


def salvar_rede_ee(ee: pd.DataFrame, nome="rede_ee", destino=CACHE):
    p = Path(destino) / f"{nome}.npz"
    np.savez(p, a=ee["a"].to_numpy(), b=ee["b"].to_numpy(), peso=ee["peso"].to_numpy())
    print(f"rede EE salva: {p}  ({len(ee):,} arestas)")


def carregar_rede_ee(nome="rede_ee", origem=CACHE) -> pd.DataFrame:
    z = np.load(Path(origem) / f"{nome}.npz")
    return pd.DataFrame({"a": z["a"], "b": z["b"], "peso": z["peso"]})


# --------------------------------------------------------------------------- #
# Estabelecimentos — ingestão chunked do CSV grande (~6 GB) em arrays compactos
# --------------------------------------------------------------------------- #
# O CSV não cabe em RAM: lemos em chunks, mantemos só a MATRIZ (ORDEM=0001 → uma
# linha por empresa), alinhamos aos códigos de nó do grafo e gravamos arrays int
# em estabelecimentos.npz (poucas centenas de MB). O 6 GB é tocado UMA vez.
UFS = ["RO", "AC", "AM", "RR", "PA", "AP", "TO", "MA", "PI", "CE", "RN", "PB", "PE", "AL",
       "SE", "BA", "MG", "ES", "RJ", "SP", "PR", "SC", "RS", "MS", "MT", "GO", "DF", "EX"]
UF_CODE = {u: i + 1 for i, u in enumerate(UFS)}
UF_NOME = {i + 1: u for i, u in enumerate(UFS)}
SIT_DESC = {0: "—", 1: "Nula", 2: "Ativa", 3: "Suspensa", 4: "Inapta", 8: "Baixada"}


def ingerir_estabelecimentos(g, arquivo="estabelecimentos.csv", dados=DADOS, destino=CACHE,
                             chunksize=1_000_000):
    """Lê o estabelecimentos.csv em chunks → arrays compactos por nó em
    ``destino/estabelecimentos.npz``. Só a matriz (uma linha por empresa). Uso de RAM baixo.
    """
    n = g.n
    out = {k: np.zeros(n, dt) for k, dt in [
        ("situacao", np.int8), ("data_inicio", np.int32), ("cnae", np.int32),
        ("cep", np.int32), ("telefone", np.int64), ("uf", np.int8), ("municipio", np.int32)]}
    usecols = [0, 1, 5, 10, 11, 18, 19, 20, 21, 22]
    names = ["CB", "ORDEM", "SIT", "DTINI", "CNAE", "CEP", "UF", "MUN", "DDD1", "TEL1"]
    t0 = time.perf_counter()
    total = casados = 0
    for ch in pd.read_csv(dados / arquivo, sep=";", encoding="latin1", header=None,
                          usecols=usecols, names=names, dtype=str, na_filter=False,
                          chunksize=chunksize):
        total += len(ch)
        ch = ch[ch["ORDEM"] == "0001"]                       # só matriz
        if ch.empty:
            continue
        code = g.idx.get_indexer("PJ:" + ch["CB"].str.zfill(8))
        ok = code >= 0
        idx = code[ok]
        casados += int(ok.sum())

        def coln(c, dt):
            return pd.to_numeric(ch[c], errors="coerce").fillna(0).to_numpy()[ok].astype(dt)

        out["situacao"][idx] = coln("SIT", np.int8)
        out["data_inicio"][idx] = coln("DTINI", np.int32)
        out["cnae"][idx] = coln("CNAE", np.int32)
        out["cep"][idx] = coln("CEP", np.int32)
        out["municipio"][idx] = coln("MUN", np.int32)
        tel = (ch["DDD1"] + ch["TEL1"]).str.replace(r"\D", "", regex=True)
        out["telefone"][idx] = pd.to_numeric(tel, errors="coerce").fillna(0).to_numpy()[ok].astype(np.int64)
        out["uf"][idx] = ch["UF"].map(UF_CODE).fillna(0).to_numpy()[ok].astype(np.int8)
        print(f"  …{total:,} linhas | {casados:,} empresas casadas", flush=True)

    Path(destino).mkdir(exist_ok=True)
    np.savez(Path(destino) / "estabelecimentos.npz", **out)
    print(f"estabelecimentos.npz salvo: {casados:,} empresas (de {total:,} linhas) "
          f"em {time.perf_counter()-t0:.0f}s")
    return casados


def carregar_estabelecimentos(origem=CACHE) -> SimpleNamespace:
    z = np.load(Path(origem) / "estabelecimentos.npz")
    return SimpleNamespace(situacao=z["situacao"], data_inicio=z["data_inicio"], cnae=z["cnae"],
                           cep=z["cep"], telefone=z["telefone"], uf=z["uf"], municipio=z["municipio"])
