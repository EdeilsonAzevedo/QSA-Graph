"""Dash — Rede empresa↔empresa e grupos econômicos.

Apresenta a rede de coparticipação societária (projeção ponderada, notebook 11) e permite:
  - buscar um CNPJ e ver o **grupo** (componente conexa) a que ele pertence;
  - alternar entre **sem clustering**, **Louvain** e **Markov Stability** para colorir subgrupos;
  - **tema claro/escuro**;
  - clicar numa empresa -> **painel lateral direito** com metadados, donos e empresas
    relacionadas de 1ª ordem (clicáveis para navegar);
  - **resumo do grupo**: nº de empresas, capital social somado, top empresas, donos do grupo,
    distribuição de natureza jurídica (proxy de nicho — CNAE real exige a base Estabelecimentos).

Enriquecimento vem do ``empresas.csv`` (capital social, natureza jurídica, porte). Resultados de
clustering por (componente, algoritmo) ficam salvos em ``grafo_cache/dash_clusters.pkl``.

Arquitetura para crescer:
  - ``init_data()`` carrega tudo 1× -> ``D``; helpers **puros** (recebem ``D``) testáveis;
  - ``build_app(D)`` monta layout + callbacks; estado do subgrafo em ``dcc.Store``.

Rodar:  .venv/bin/python src/app_grupos.py     (abrir http://localhost:8050)
"""
import sys
import pickle
from pathlib import Path
from types import SimpleNamespace
from collections import Counter

import numpy as np
import pandas as pd
from dash import Dash, html, dcc, Input, Output, State, no_update, ctx, ALL
import dash_cytoscape as cyto

sys.path.insert(0, str(Path(__file__).resolve().parent))
import redesocios as rds

# --------------------------------------------------------------------------- #
# CONFIG
# --------------------------------------------------------------------------- #
DADOS = Path("dados")
REDE_EE = "rede_ee_K10_newman"
MAX_NOS = 350
CNPJ_INICIAL = None
CARREGAR_EMPRESAS = True                  # capital/natureza/porte do empresas.csv (pesado no boot)
CACHE_CLUSTERS = Path("grafo_cache/dash_clusters.pkl")

PALETA = [
    "#4f9dde", "#e0883a", "#16a34a", "#dc2626", "#7c3aed", "#0891b2", "#db2777",
    "#65a30d", "#ea580c", "#2563eb", "#9333ea", "#0d9488", "#c026d3", "#ca8a04",
    "#475569", "#15803d", "#b91c1c", "#1d4ed8", "#a16207", "#0e7490",
]
COR_NEUTRA = "#5b8def"
ALGORITMOS = {"none": "Sem clustering", "louvain": "Louvain", "markov": "Markov Stability"}
PORTE_DESC = {"00": "Não informado", "01": "MEI", "03": "EPP", "05": "Demais"}
# cor do nó por situação cadastral (ativa=verde … baixada=vermelho)
SIT_COR = {2: "#16a34a", 8: "#dc2626", 4: "#ea580c", 3: "#f59e0b", 1: "#94a3b8", 0: "#475569"}
ANO_ATUAL = 2026


def fmt_brl(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "—"
    return ("R$ " + f"{v:,.2f}").replace(",", "X").replace(".", ",").replace("X", ".")


# --------------------------------------------------------------------------- #
# DATA
# --------------------------------------------------------------------------- #
def _csr_sym(a, b, w, n):
    src = np.concatenate([a, b]); dst = np.concatenate([b, a])
    wd = np.concatenate([w, w]).astype(np.float32)
    o = np.argsort(src, kind="stable")
    src, dst, wd = src[o], dst[o], wd[o]
    indptr = np.searchsorted(src, np.arange(n + 1)).astype(np.int64)
    return indptr, dst.astype(np.int64), wd


def _carregar_empresas(g):
    """Atributos do empresas.csv alinhados aos códigos de nó: capital, natureza, porte."""
    try:
        emp = pd.read_csv(DADOS / "empresas.csv", sep=";", encoding="latin1", header=None,
                          usecols=[0, 2, 4, 5], names=["CB", "NAT", "CAP", "PORTE"],
                          dtype=str, na_filter=False)
    except FileNotFoundError:
        print("empresas.csv ausente — painel sem capital/natureza", flush=True)
        return None
    code = g.idx.get_indexer("PJ:" + emp["CB"].str.zfill(8))
    ok = code >= 0
    capital = np.full(g.n, np.nan, dtype=np.float32)
    capital[code[ok]] = pd.to_numeric(emp["CAP"].str.replace(",", ".", regex=False),
                                      errors="coerce").to_numpy()[ok]
    natureza = np.zeros(g.n, dtype="U4"); natureza[code[ok]] = emp["NAT"].to_numpy()[ok]
    porte = np.zeros(g.n, dtype="U2"); porte[code[ok]] = emp["PORTE"].to_numpy()[ok]
    del emp
    return SimpleNamespace(capital=capital, natureza=natureza, porte=porte)


def init_data():
    print("carregando grafo (rótulos + sócios)…", flush=True)
    g = rds.carregar_grafo()
    print("carregando rede empresa↔empresa…", flush=True)
    ee = rds.carregar_rede_ee(REDE_EE)
    a, b = ee["a"].to_numpy(), ee["b"].to_numpy()
    peso = ee["peso"].to_numpy().astype(np.float32)
    nodes_ee, inv = np.unique(np.concatenate([a, b]), return_inverse=True)
    na = len(a)
    a2, b2 = inv[:na].astype(np.int64), inv[na:].astype(np.int64)
    N = len(nodes_ee)

    comp = rds.rotular_componentes(a2, b2, N)
    tam_comp = np.bincount(comp).astype(np.int64)
    indptr, indices, weights = _csr_sym(a2, b2, peso, N)

    nat_desc = {}
    try:
        nat_desc = rds.ler_lookup("naturezas.csv")
    except Exception:
        pass
    emp = _carregar_empresas(g) if CARREGAR_EMPRESAS else None

    estab = None
    try:
        estab = rds.carregar_estabelecimentos()
    except FileNotFoundError:
        print("estabelecimentos.npz ausente — rode 'python ingerir_estab.py' p/ situação/CNAE", flush=True)
    cnae_desc = {}
    try:
        cnae_desc = rds.ler_lookup("cnaes.csv")
    except Exception:
        pass

    cache = {}
    if CACHE_CLUSTERS.exists():
        try:
            cache = pickle.loads(CACHE_CLUSTERS.read_bytes())
        except Exception:
            cache = {}

    D = SimpleNamespace(
        g=g, nodes_ee=nodes_ee, idx_ee=pd.Index(nodes_ee), comp_ee=comp, tam_comp=tam_comp,
        indptr=indptr, indices=indices, weights=weights, N=N,
        emp=emp, nat_desc=nat_desc, estab=estab, cnae_desc=cnae_desc, cache=cache,
    )
    D.cnpj_inicial = _escolher_inicial(D)
    print(f"pronto: {N:,} empresas | {na:,} arestas EE | "
          f"{int((tam_comp >= 2).sum()):,} grupos | empresas.csv: {'sim' if emp else 'não'}",
          flush=True)
    return D


def _escolher_inicial(D):
    if CNPJ_INICIAL:
        return CNPJ_INICIAL
    faixa = np.where((D.tam_comp >= 40) & (D.tam_comp <= 150))[0]
    cid = int(faixa[np.argmax(D.tam_comp[faixa])]) if len(faixa) else int(D.tam_comp.argmax())
    membro = int(np.where(D.comp_ee == cid)[0][0])
    return str(D.g.nodes[int(D.nodes_ee[membro])])


# --------------------------------------------------------------------------- #
# HELPERS PUROS
# --------------------------------------------------------------------------- #
def resolver(D, seed):
    try:
        code = rds.id_para_codigo(D.g, seed.strip())
    except KeyError:
        return None
    loc = int(D.idx_ee.get_indexer([code])[0])
    return loc if loc >= 0 else None


def subgrafo(D, loc, max_nos=MAX_NOS):
    cid = int(D.comp_ee[loc])
    membros = np.where(D.comp_ee == cid)[0]
    if len(membros) <= max_nos:
        return membros, cid, False
    return _ego_por_peso(D, loc, max_nos), cid, True


def _ego_por_peso(D, loc, max_nos):
    import heapq
    vis = {loc}; heap = []
    def empurrar(u):
        s, e = D.indptr[u], D.indptr[u + 1]
        for m, w in zip(D.indices[s:e].tolist(), D.weights[s:e].tolist()):
            if m not in vis:
                heapq.heappush(heap, (-w, m))
    empurrar(loc)
    while heap and len(vis) < max_nos:
        _, m = heapq.heappop(heap)
        if m in vis:
            continue
        vis.add(m); empurrar(m)
    return np.fromiter(vis, dtype=np.int64, count=len(vis))


def arestas_internas(D, nodes_local):
    pos = {int(n): i for i, n in enumerate(nodes_local.tolist())}
    us, vs, ws = [], [], []
    for n in nodes_local.tolist():
        s, e = D.indptr[n], D.indptr[n + 1]
        for m, w in zip(D.indices[s:e].tolist(), D.weights[s:e].tolist()):
            if n < m and m in pos:
                us.append(pos[n]); vs.append(pos[m]); ws.append(float(w))
    return np.array(us, np.int64), np.array(vs, np.int64), np.array(ws, np.float32)


def clusterizar(D, cid, m, u, v, w, algo):
    if algo == "none" or m == 0:
        return np.zeros(m, dtype=np.int64)
    key = (REDE_EE, int(cid), int(m), algo)
    if key in D.cache:
        return D.cache[key]
    import scipy.sparse as sp
    A = sp.coo_matrix((np.concatenate([w, w]), (np.concatenate([u, v]), np.concatenate([v, u]))),
                      shape=(m, m)).tocsr()
    lab = np.zeros(m, dtype=np.int64)
    try:
        lab = _louvain(A, m) if algo == "louvain" else _markov(A, m)
    except Exception as exc:
        print(f"clusterizar({algo}) falhou: {exc}", flush=True)
        lab = _louvain(A, m)
    D.cache[key] = lab
    try:
        CACHE_CLUSTERS.write_bytes(pickle.dumps(D.cache))
    except Exception:
        pass
    return lab


def _louvain(A, m):
    import networkx as nx
    from networkx.algorithms import community as nxc
    G = nx.from_scipy_sparse_array(A)
    parts = nxc.louvain_communities(G, weight="weight", seed=42)
    lab = np.zeros(m, dtype=np.int64)
    for ci, grp in enumerate(parts):
        for x in grp:
            lab[x] = ci
    return lab


def _markov(A, m):
    import pygenstability as pgs
    res = pgs.run(A, constructor="continuous_normalized", min_scale=-1.5, max_scale=0.5,
                  n_scale=12, n_tries=20, with_optimal_scales=True,
                  result_file="grafo_cache/ms_dash_tmp.pkl", n_workers=2, tqdm_disable=True)
    sels = list(res.get("selected_partitions", []))
    i = int(sels[len(sels) // 2]) if sels else 6
    return np.asarray(res["community_id"][i], dtype=np.int64)


def montar_elementos(D, nodes_local, u, v, w, labels, seed_local, cor_modo="subgrupo"):
    m = len(nodes_local)
    forca = np.zeros(m, dtype=np.float64)
    np.add.at(forca, u, w); np.add.at(forca, v, w)
    fmax = forca.max() if m and forca.max() > 0 else 1.0
    wmax = w.max() if len(w) and w.max() > 0 else 1.0
    uniq = {int(c): i for i, c in enumerate(np.unique(labels).tolist())}
    multi = len(uniq) > 1
    els = []
    for i in range(m):
        code = int(D.nodes_ee[nodes_local[i]])
        sit = _sit(D, code)
        if cor_modo == "situacao" and D.estab is not None:
            cor = SIT_COR.get(sit, SIT_COR[0])
        else:
            cor = PALETA[uniq[int(labels[i])] % len(PALETA)] if multi else COR_NEUTRA
        els.append({"data": {
            "id": str(D.g.nodes[code]), "rotulo": str(D.g.rotulo[code]),
            "comunidade": int(labels[i]), "forca_n": float(forca[i] / fmax), "cor": cor,
            "distress": "1" if sit in (3, 4, 8) else "",
            "semente": "1" if nodes_local[i] == seed_local else "",
        }})
    nl = nodes_local.tolist()
    for j in range(len(u)):
        els.append({"data": {
            "id": f"e{u[j]}_{v[j]}",
            "source": str(D.g.nodes[int(D.nodes_ee[nl[u[j]]])]),
            "target": str(D.g.nodes[int(D.nodes_ee[nl[v[j]]])]),
            "wn": float(w[j] / wmax), "peso": round(float(w[j]), 3),
        }})
    return els


def construir_view(D, seed, algo, cor_modo="subgrupo", max_nos=MAX_NOS):
    loc = resolver(D, seed)
    if loc is None:
        return [], f"CNPJ não encontrado na rede: {seed}", None, None, None
    nodes_local, cid, cortado = subgrafo(D, loc, max_nos)
    u, v, w = arestas_internas(D, nodes_local)
    labels = clusterizar(D, cid, len(nodes_local), u, v, w, algo)
    els = montar_elementos(D, nodes_local, u, v, w, labels, loc, cor_modo)
    pos = np.where(nodes_local == loc)[0]
    seed_com = int(labels[pos[0]]) if len(pos) else 0
    tam = int(D.tam_comp[cid])
    aviso = f"Grupo {cid}: {tam:,} empresas"
    if cortado:
        aviso += f" — exibindo as {len(nodes_local)} de maior vínculo"
    if algo != "none":
        aviso += (f" · {len(np.unique(labels))} subgrupos · "
                  f"o CNPJ buscado está no SUBGRUPO {seed_com}")
    if cor_modo == "situacao" and D.estab is None:
        aviso += " · ⚠ situação indisponível — rode 'python ingerir_estab.py'"
    return els, aviso, nodes_local, cid, seed_com


# ---- metadados de empresa e de grupo (usam empresas.csv + grafo bipartido) ---- #
def _sit(D, code):
    return int(D.estab.situacao[code]) if D.estab is not None else 0


def _cnae_label(D, code):
    cv = int(D.estab.cnae[code]) if D.estab is not None else 0
    return D.cnae_desc.get(str(cv).zfill(7), str(cv)) if cv else None


def _idade(dtini):
    ano = int(dtini) // 10000
    return (ANO_ATUAL - ano) if ano > 1900 else None


def dados_empresa(D, code):
    c = int(code)
    info = {"id": str(D.g.nodes[c]), "rotulo": str(D.g.rotulo[c])}
    if D.emp is not None:
        info["capital"] = float(D.emp.capital[c])
        info["natureza"] = D.nat_desc.get(str(D.emp.natureza[c]), str(D.emp.natureza[c]))
        info["porte"] = PORTE_DESC.get(str(D.emp.porte[c]), str(D.emp.porte[c]))
    if D.estab is not None:
        info["situacao"] = rds.SIT_DESC.get(_sit(D, c), "—")
        info["idade"] = _idade(int(D.estab.data_inicio[c]))
        info["cnae"] = _cnae_label(D, c)
        info["uf"] = rds.UF_NOME.get(int(D.estab.uf[c]), "—")
    # donos (sócios) via grafo bipartido: arestas onde c é EMPRESA
    donos = []
    e_in = D.g.eid_in[D.g.indptr_in[c]:D.g.indptr_in[c + 1]]
    for e in e_in.tolist():
        s = int(D.g.src[e])
        donos.append((str(D.g.rotulo[s]),
                      D.g.qual_desc.get(int(D.g.qual[e]), str(int(D.g.qual[e]))),
                      str(D.g.nodes[s])))
    info["donos"] = donos[:30]
    # empresas relacionadas de 1ª ordem (vizinhas na rede EE), ordenadas por peso
    rel = []
    loc = int(D.idx_ee.get_indexer([c])[0])
    if loc >= 0:
        s, e = D.indptr[loc], D.indptr[loc + 1]
        viz = D.indices[s:e]; pes = D.weights[s:e]
        for m, p in sorted(zip(viz.tolist(), pes.tolist()), key=lambda x: -x[1])[:20]:
            gc = int(D.nodes_ee[m])
            rel.append((str(D.g.nodes[gc]), str(D.g.rotulo[gc]), round(float(p), 3)))
    info["relacionadas"] = rel
    return info


def dados_pessoa(D, code):
    """Metadados de uma PF: empresas em que é sócia (via grafo bipartido), com qualificação."""
    c = int(code)
    emps = []
    e_out = D.g.eid_out[D.g.indptr_out[c]:D.g.indptr_out[c + 1]]   # c é sócio -> empresas
    for e in e_out.tolist():
        t = int(D.g.dst[e])
        emps.append((str(D.g.nodes[t]), str(D.g.rotulo[t]),
                     D.g.qual_desc.get(int(D.g.qual[e]), str(int(D.g.qual[e])))))
    return {"id": str(D.g.nodes[c]), "rotulo": str(D.g.rotulo[c]), "empresas": emps}


def dados_grupo(D, nodes_local):
    codes = D.nodes_ee[nodes_local].astype(np.int64)
    n = len(codes)
    res = {"n_empresas": n}
    if D.emp is not None:
        cap = D.emp.capital[codes]
        res["capital_total"] = float(np.nansum(cap))
        ordem = np.argsort(np.nan_to_num(cap, nan=-1))[::-1][:10]
        res["top_empresas"] = [(str(D.g.rotulo[int(codes[i])]), float(cap[i])) for i in ordem]
        nats = [D.nat_desc.get(str(D.emp.natureza[int(c)]), "—") for c in codes]
        res["nichos"] = Counter(nats).most_common(6)
    else:
        res["top_empresas"] = [(str(D.g.rotulo[int(c)]), None) for c in codes[:10]]
    # distress + nicho real + idade, da Estabelecimentos
    if D.estab is not None:
        sit = D.estab.situacao[codes]
        res["distress"] = {"total": n, "ativas": int((sit == 2).sum()),
                           "baixadas": int((sit == 8).sum()),
                           "inaptas_susp": int(np.isin(sit, [3, 4]).sum())}
        cnaes = [_cnae_label(D, int(c)) or "—" for c in codes]
        res["nichos"] = Counter(cnaes).most_common(6)              # nicho real sobrepõe natureza
        anos = D.estab.data_inicio[codes] // 10000
        anos = anos[anos > 1900]
        if len(anos):
            res["idade_mediana"] = int(ANO_ATUAL - np.median(anos))
            ano_pico, qt = Counter(anos.tolist()).most_common(1)[0]
            res["criacao_pico"] = (int(ano_pico), int(qt))
    # donos do grupo: pessoas que são sócias de mais empresas do grupo
    cnt = Counter()
    for c in codes.tolist():
        for e in D.g.eid_in[D.g.indptr_in[c]:D.g.indptr_in[c + 1]].tolist():
            cnt[int(D.g.src[e])] += 1
    res["donos_grupo"] = [(str(D.g.rotulo[s]), k) for s, k in cnt.most_common(8)]
    return res


def ego_bipartite(g, code, profundidade=1, max_grau=200, max_nos=600):
    """Ego-rede no grafo bipartido ORIGINAL (empresa↔sócio) até `profundidade` saltos.

    Nós PJ (empresa) e PF (pessoa). Um hub (grau > max_grau) entra mas NÃO é expandido;
    `max_nos` limita o total exibido. Vizinhos processados por grau crescente (vínculos menos
    promíscuos primeiro), para o corte preservar as conexões mais informativas.
    """
    from collections import deque
    c0 = int(code)
    nivel = {c0: 0}
    fila = deque([(c0, 0)])
    arestas = set()
    truncado = False
    while fila:
        c, d = fila.popleft()
        if d >= profundidade:
            continue
        e_out = g.eid_out[g.indptr_out[c]:g.indptr_out[c + 1]]   # c é sócio  -> empresas
        e_in = g.eid_in[g.indptr_in[c]:g.indptr_in[c + 1]]       # c é empresa -> sócios
        incid = np.concatenate([e_out, e_in])
        if c != c0 and incid.size > max_grau:                    # hub interno: não expande
            continue
        outro = np.where(g.src[incid] == c, g.dst[incid], g.src[incid])
        incid = incid[np.argsort(g.grau[outro], kind="stable")]
        for e in incid.tolist():
            s, t = int(g.src[e]), int(g.dst[e])
            arestas.add(e)
            for v in (s, t):
                if v not in nivel:
                    if len(nivel) >= max_nos:
                        truncado = True
                        continue
                    nivel[v] = d + 1
                    fila.append((v, d + 1))
    els = []
    for c, dist in nivel.items():
        els.append({"data": {
            "id": str(g.nodes[c]), "rotulo": str(g.rotulo[c]),
            "tipo": "PJ" if g.tipo_pj[c] else "PF", "dist": dist,
            "grau": int(g.grau[c]), "semente": "1" if c == c0 else ""}})
    for e in arestas:
        s, t = int(g.src[e]), int(g.dst[e])
        if s in nivel and t in nivel:
            els.append({"data": {
                "id": f"e{e}", "source": str(g.nodes[s]), "target": str(g.nodes[t]),
                "qualificacao": g.qual_desc.get(int(g.qual[e]), str(int(g.qual[e]))),
                "tipo_socio": rds.TIPO_SOCIO.get(str(int(g.ident[e])), "?")}})
    return els, len(nivel), truncado


# --------------------------------------------------------------------------- #
# ESTILO + TEMAS
# --------------------------------------------------------------------------- #
def stylesheet(tema):
    texto = "#cbd5e1" if tema == "escuro" else "#1e293b"
    outline = "#0f172a" if tema == "escuro" else "#ffffff"
    edge = "#475569" if tema == "escuro" else "#94a3b8"
    return [
        {"selector": "node", "style": {
            "label": "data(rotulo)", "font-size": "9px", "color": texto,
            "text-wrap": "ellipsis", "text-max-width": "90px",
            "text-outline-color": outline, "text-outline-width": 1.5,
            "background-color": "data(cor)",
            "width": "mapData(forca_n, 0, 1, 16, 54)", "height": "mapData(forca_n, 0, 1, 16, 54)",
            "border-width": 1, "border-color": outline}},
        {"selector": '[distress = "1"]', "style": {"border-width": 3, "border-color": "#dc2626"}},
        {"selector": '[semente = "1"]', "style": {
            "border-width": 4, "border-color": "#fde047", "font-size": "11px", "z-index": 99}},
        {"selector": "node:selected", "style": {"border-width": 4, "border-color": "#ef4444"}},
        {"selector": "edge", "style": {
            "width": "mapData(wn, 0, 1, 0.6, 6)", "line-color": edge,
            "curve-style": "haystack", "opacity": 0.6}},
    ]

def stylesheet_bip(tema):
    """Estilo do grafo bipartido: PJ=quadrado azul, PF=círculo laranja, tamanho ∝ grau."""
    texto = "#cbd5e1" if tema == "escuro" else "#1e293b"
    outline = "#0f172a" if tema == "escuro" else "#ffffff"
    edge = "#475569" if tema == "escuro" else "#94a3b8"
    return [
        {"selector": "node", "style": {
            "label": "data(rotulo)", "font-size": "9px", "color": texto,
            "text-wrap": "ellipsis", "text-max-width": "90px",
            "text-outline-color": outline, "text-outline-width": 1.5,
            "width": "mapData(grau, 1, 50, 14, 48)", "height": "mapData(grau, 1, 50, 14, 48)",
            "border-width": 1, "border-color": outline}},
        {"selector": '[tipo = "PJ"]', "style": {"background-color": "#4f9dde", "shape": "round-rectangle"}},
        {"selector": '[tipo = "PF"]', "style": {"background-color": "#e0883a", "shape": "ellipse"}},
        {"selector": '[semente = "1"]', "style": {
            "border-width": 4, "border-color": "#fde047", "font-size": "11px", "z-index": 99}},
        {"selector": "node:selected", "style": {"border-width": 4, "border-color": "#ef4444"}},
        {"selector": "edge", "style": {
            "width": 1, "line-color": edge, "curve-style": "bezier",
            "target-arrow-shape": "triangle", "target-arrow-color": edge, "arrow-scale": 0.7,
            "opacity": 0.6}},
    ]


BG = {"escuro": "#0f172a", "claro": "#f1f5f9"}

_INDEX = """<!DOCTYPE html><html><head>{%metas%}<title>{%title%}</title>{%favicon%}{%css%}
<style>
  body{margin:0;font-family:Inter,system-ui,sans-serif}
  ::-webkit-scrollbar{width:8px}::-webkit-scrollbar-thumb{background:#94a3b8;border-radius:4px}
  #root{height:100vh}
  .topbar{height:54px;display:flex;align-items:center;gap:12px;padding:0 22px;box-sizing:border-box;
          background:linear-gradient(90deg,#1d4ed8,#0891b2);color:#fff}
  .brand{font-size:19px;font-weight:800;letter-spacing:.2px}
  .brand-sub{font-size:12px;opacity:.85;align-self:center}
  .screen{display:flex;height:calc(100vh - 102px)}
  .painel,.drawer{width:320px;padding:20px;box-sizing:border-box;overflow-y:auto}
  .drawer{width:340px;border-left:1px solid var(--bd);transition:width .2s}
  .painel{border-right:1px solid var(--bd)}
  h1{font-size:18px;margin:0 0 2px}.sub{color:#64748b;font-size:12px;margin-bottom:16px}
  .lbl{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:#64748b;margin:14px 0 6px}
  input{background:var(--in);border:1px solid var(--bd);color:var(--tx);border-radius:8px;padding:9px 11px;width:100%;box-sizing:border-box;font-family:inherit}
  input:focus{outline:none;border-color:#5b8def}
  .btn{border:none;color:#fff;background:#5b8def;border-radius:8px;padding:9px;width:100%;cursor:pointer;font-weight:600;margin-top:8px;font-family:inherit}
  .btn:hover{filter:brightness(1.08)}
  .btn.sec{background:var(--in);border:1px solid var(--bd);color:var(--tx)}
  .radio label,.tema label{display:block;padding:7px 10px;margin:4px 0;background:var(--in);border:1px solid var(--bd);border-radius:8px;color:var(--tx);font-size:13px;cursor:pointer}
  .tema label{display:inline-block;width:46%}
  .radio input,.tema input{width:auto;margin-right:8px}
  .card{background:var(--in);border:1px solid var(--bd);border-radius:10px;padding:12px;font-size:13px;color:var(--tx);margin-top:8px}
  .rel{display:block;width:100%;text-align:left;background:transparent;border:none;color:#5b8def;padding:3px 0;cursor:pointer;font-size:12px;font-family:inherit}
  .rel:hover{text-decoration:underline}
  .meta{color:#64748b;font-size:11px}
  /* tema escuro (default) */
  #root{--tx:#e2e8f0;--in:#1e293b;--bd:#334155;background:#0f172a;color:#e2e8f0}
  .painel{background:#0b1220}
  /* tema claro */
  #root.claro{--tx:#1e293b;--in:#ffffff;--bd:#cbd5e1;background:#f1f5f9;color:#1e293b}
  #root.claro .painel{background:#ffffff}
  #root.claro .drawer{background:#ffffff}
</style></head>
<body>{%app_entry%}<footer>{%config%}{%scripts%}{%renderer%}</footer></body></html>"""


# --------------------------------------------------------------------------- #
# APP
# --------------------------------------------------------------------------- #
def build_app(D):
    app = Dash(__name__)
    app.title = "Grupos Econômicos"
    app.index_string = _INDEX

    painel = html.Div(className="painel", children=[
        html.H1("Grupos Econômicos"),
        html.Div("Rede de coparticipação societária", className="sub"),

        html.Div("Tema", className="lbl"),
        dcc.RadioItems(id="tema", className="tema", inline=True,
                       options=[{"label": "Escuro", "value": "escuro"},
                                {"label": "Claro", "value": "claro"}], value="escuro"),

        html.Div("Buscar CNPJ", className="lbl"),
        dcc.Input(id="busca", type="text", value=D.cnpj_inicial, debounce=True,
                  placeholder="CNPJ básico (8 díg) ou PJ:…"),
        html.Button("Buscar grupo", id="btn-buscar", className="btn", n_clicks=0),

        html.Div("Visualização do grupo", className="lbl"),
        dcc.RadioItems(id="algo", className="radio",
                       options=[{"label": v, "value": k} for k, v in ALGORITMOS.items()],
                       value="none"),
        html.Button("Visualizar", id="btn-aplicar", className="btn sec", n_clicks=0),

        html.Div("Colorir por", className="lbl"),
        dcc.RadioItems(id="cor-modo", className="tema", inline=True,
                       options=[{"label": "Subgrupo", "value": "subgrupo"},
                                {"label": "Situação", "value": "situacao"}], value="subgrupo"),

        dcc.Checklist(id="isolar", className="radio",
                      options=[{"label": "Isolar só o subgrupo do CNPJ buscado", "value": "on"}],
                      value=[]),
        html.Div("Mostrar apenas os subgrupos", className="lbl"),
        dcc.Dropdown(id="grupos-sel", multi=True, placeholder="todos os subgrupos"),

        html.Div(id="aviso", className="card"),
        html.Div("Resumo do grupo", className="lbl"),
        html.Div(id="grupo", className="card"),
        dcc.Store(id="store-seed"), dcc.Store(id="nav"), dcc.Store(id="store-els"),
    ])

    canvas = cyto.Cytoscape(
        id="grafo", elements=[], stylesheet=stylesheet("escuro"),
        layout={"name": "cose", "animate": False, "nodeRepulsion": 9000,
                "idealEdgeLength": 70, "gravity": 0.2},
        style={"flex": 1, "height": "100%", "background": BG["escuro"]},
    )

    drawer = html.Div(id="drawer", className="drawer", children=[
        html.Div("Clique numa empresa", className="meta")])

    grupos_screen = html.Div(className="screen", children=[painel, canvas, drawer])

    # ---- 2ª aba: conexões no grafo bipartido original ----
    painel2 = html.Div(className="painel", children=[
        html.H1("Conexões diretas"),
        html.Div("Grafo original empresa↔sócio", className="sub"),
        html.Div("Buscar CNPJ", className="lbl"),
        dcc.Input(id="busca2", type="text", value=D.cnpj_inicial, debounce=True,
                  placeholder="CNPJ básico (8 díg) ou PJ:/PF:…"),
        html.Div("Profundidade", className="lbl"),
        dcc.Slider(id="prof", min=1, max=10, step=1, value=1,
                   marks={1: "1ª", 2: "2", 3: "3", 5: "5", 7: "7", 10: "10"}),
        html.Div("Limite de grau (corta hubs)", className="lbl"),
        dcc.Input(id="maxgrau", type="number", value=200, min=10, step=10),
        html.Button("Ver conexões", id="btn-buscar2", className="btn", n_clicks=0),
        html.Div(id="aviso2", className="card"),
        html.Div([html.Span("■ ", style={"color": "#4f9dde"}), "Empresa  ",
                  html.Span("● ", style={"color": "#e0883a"}), "Pessoa"],
                 className="meta", style={"marginTop": "10px"}),
        dcc.Store(id="nav2"),
    ])
    canvas2 = cyto.Cytoscape(
        id="grafo2", elements=[], stylesheet=stylesheet_bip("escuro"),
        layout={"name": "cose", "animate": False, "nodeRepulsion": 8000, "idealEdgeLength": 80},
        style={"flex": 1, "height": "100%", "background": BG["escuro"]},
    )
    drawer2 = html.Div(id="drawer2", className="drawer",
                       children=[html.Div("Clique num nó", className="meta")])
    conexoes_screen = html.Div(className="screen", children=[painel2, canvas2, drawer2])

    header = html.Div(className="topbar", children=[
        html.Span("🕸️", style={"fontSize": "22px"}),
        html.Span("Rede de Sócios", className="brand"),
        html.Span("Grupos econômicos & risco de crédito · base CNPJ/QSA — Receita Federal",
                  className="brand-sub"),
    ])
    app.layout = html.Div(id="root", className="", children=[
        header,
        dcc.Tabs(id="tabs", value="grupos", children=[
            dcc.Tab(label="Grupos econômicos", value="grupos", children=[grupos_screen]),
            dcc.Tab(label="Conexões (base original)", value="conexoes", children=[conexoes_screen]),
        ]),
    ])

    # ---- tema (aplica nos dois grafos) ----
    @app.callback(Output("root", "className"), Output("grafo", "stylesheet"),
                  Output("grafo", "style"), Output("grafo2", "stylesheet"),
                  Output("grafo2", "style"), Input("tema", "value"))
    def trocar_tema(tema):
        cls = "claro" if tema == "claro" else ""
        style = {"flex": 1, "height": "100%", "background": BG.get(tema, BG["escuro"])}
        return cls, stylesheet(tema), style, stylesheet_bip(tema), style

    # ---- busca / aplicar / navegação -> grafo + resumo do grupo ----
    @app.callback(
        Output("store-els", "data"), Output("aviso", "children"),
        Output("grupo", "children"), Output("store-seed", "data"),
        Output("grupos-sel", "options"), Output("grupos-sel", "value"),
        Input("btn-buscar", "n_clicks"), Input("busca", "n_submit"),
        Input("btn-aplicar", "n_clicks"), Input("nav", "data"), Input("cor-modo", "value"),
        Input("isolar", "value"),
        State("busca", "value"), State("algo", "value"), State("store-seed", "data"),
        prevent_initial_call=False,
    )
    def render(_b, _s, _a, nav, cor_modo, isolar, busca, algo, seed_store):
        gat = ctx.triggered_id
        if gat == "nav" and nav:
            seed = nav
        elif gat in ("btn-buscar", "busca", None):
            seed = busca
        else:
            seed = seed_store or busca
        if not seed:
            return no_update, "Digite um CNPJ.", no_update, no_update, no_update, no_update
        els, aviso, nodes_local, _cid, seed_com = construir_view(
            D, seed, algo or "none", cor_modo or "subgrupo")
        if nodes_local is None:
            return [], aviso, "", seed, [], []
        coms = Counter(x["data"]["comunidade"] for x in els if "source" not in x["data"])
        opts = [{"label": ("⭐ " if c == seed_com else "") + f"Subgrupo {c} · {n} emp", "value": c}
                for c, n in sorted(coms.items())]
        valor = [seed_com] if (isolar and "on" in isolar) else list(coms)
        return els, aviso, _card_grupo(dados_grupo(D, nodes_local)), seed, opts, valor

    # ---- filtrar: mostra só os subgrupos escolhidos ----
    @app.callback(Output("grafo", "elements"), Input("store-els", "data"),
                  Input("grupos-sel", "value"))
    def filtrar(els, sel):
        if not els:
            return []
        if not sel:                                  # vazio/None = todos
            return els
        sel = set(sel)
        nos = [x for x in els if "source" not in x["data"] and x["data"]["comunidade"] in sel]
        ids = {x["data"]["id"] for x in nos}
        ars = [x for x in els if "source" in x["data"]
               and x["data"]["source"] in ids and x["data"]["target"] in ids]
        return nos + ars

    # ---- clique numa empresa -> painel direito ----
    @app.callback(Output("drawer", "children"), Input("grafo", "tapNodeData"),
                  prevent_initial_call=True)
    def abrir_drawer(d):
        if not d:
            return no_update
        loc = int(D.idx_ee.get_indexer([rds.id_para_codigo(D.g, d["id"])])[0])
        code = int(D.nodes_ee[loc]) if loc >= 0 else rds.id_para_codigo(D.g, d["id"])
        return _card_empresa(dados_empresa(D, code))

    # ---- clique numa empresa relacionada -> re-centra a busca ----
    @app.callback(Output("nav", "data"), Output("busca", "value"),
                  Input({"type": "rel", "code": ALL}, "n_clicks"), prevent_initial_call=True)
    def navegar(_clicks):
        t = ctx.triggered_id
        if not t or not any(_clicks):
            return no_update, no_update
        return t["code"], t["code"]

    # ---- 2ª aba: ego-rede no grafo bipartido, profundidade 1–3 ----
    @app.callback(
        Output("grafo2", "elements"), Output("aviso2", "children"),
        Input("btn-buscar2", "n_clicks"), Input("busca2", "n_submit"), Input("prof", "value"),
        Input("nav2", "data"),
        State("busca2", "value"), State("maxgrau", "value"), prevent_initial_call=False,
    )
    def render_conexoes(_b, _s, prof, nav2, busca, maxgrau):
        gat = ctx.triggered_id
        seed = nav2 if gat == "nav2" and nav2 else busca
        if not seed:
            return no_update, "Digite um CNPJ."
        try:
            code = rds.id_para_codigo(D.g, seed.strip())
        except KeyError:
            return [], f"Não encontrado: {seed}"
        prof = int(prof or 1)
        els, n, trunc = ego_bipartite(D.g, code, profundidade=prof, max_grau=int(maxgrau or 200))
        aviso = f"{n} nós até profundidade {prof}"
        if trunc:
            aviso += " — truncado (suba o limite de grau ou reduza a profundidade)"
        return els, aviso

    # ---- aba 2: clique num nó -> painel direito de metadados ----
    @app.callback(Output("drawer2", "children"), Input("grafo2", "tapNodeData"),
                  prevent_initial_call=True)
    def abrir_drawer2(d):
        if not d:
            return no_update
        return _card_no2(D, d)

    # ---- aba 2: clique num vizinho do painel -> re-centra a busca ----
    @app.callback(Output("nav2", "data"), Output("busca2", "value"),
                  Input({"type": "rel2", "code": ALL}, "n_clicks"), prevent_initial_call=True)
    def navegar2(_clicks):
        t = ctx.triggered_id
        if not t or not any(_clicks):
            return no_update, no_update
        return t["code"], t["code"]

    return app


# ---- renderizadores de cartão (HTML) ----
def _bloco_estab(info):
    """Situação cadastral (colorida) + CNAE + idade/UF — comum aos dois painéis."""
    if "situacao" not in info:
        return []
    cor = {"Ativa": "#16a34a", "Baixada": "#dc2626"}.get(info["situacao"], "#ea580c")
    idade = f"{info['idade']} anos" if info.get("idade") is not None else "—"
    return [html.Div("Situação cadastral", className="lbl"),
            html.Div(info["situacao"], style={"color": cor, "fontWeight": 600}),
            html.Div("Atividade (CNAE)", className="lbl"), html.Div(info.get("cnae") or "—"),
            html.Div("Idade · UF", className="lbl"), html.Div(f"{idade} · {info.get('uf', '—')}")]


def _card_empresa(info):
    filhos = [html.H1(info["rotulo"][:48]),
              html.Div(info["id"], className="meta")]
    if "capital" in info:
        filhos += [
            html.Div("Capital social", className="lbl"), html.Div(fmt_brl(info["capital"])),
            html.Div("Natureza jurídica", className="lbl"), html.Div(info["natureza"]),
            html.Div("Porte", className="lbl"), html.Div(info["porte"])]
    filhos += _bloco_estab(info)
    filhos.append(html.Div(f"Donos / sócios ({len(info['donos'])})", className="lbl"))
    filhos += [html.Div([html.Span(nome[:34]), html.Span(f"  · {qual}", className="meta")])
               for nome, qual, _ in info["donos"]] or [html.Div("—", className="meta")]
    filhos.append(html.Div(f"Empresas relacionadas — 1ª ordem ({len(info['relacionadas'])})",
                           className="lbl"))
    filhos += [html.Button(f"{rot[:30]}  ({p})", id={"type": "rel", "code": nid},
                           className="rel", n_clicks=0)
               for nid, rot, p in info["relacionadas"]] or [html.Div("—", className="meta")]
    return filhos


def _card_grupo(res):
    filhos = [html.Div([html.B(f"{res['n_empresas']} empresas")])]
    if "capital_total" in res:
        filhos.append(html.Div(["Capital somado: ", html.B(fmt_brl(res["capital_total"]))]))
    if res.get("distress"):
        d = res["distress"]
        mortas = d["baixadas"] + d["inaptas_susp"]
        pct = 100 * mortas / d["total"] if d["total"] else 0
        cor = "#dc2626" if pct >= 30 else "#ea580c" if pct >= 10 else "#16a34a"
        filhos += [html.Div("Saúde do grupo", className="lbl"),
                   html.Div([html.B(f"{pct:.0f}% comprometidas", style={"color": cor}),
                             html.Span(f"  ({d['baixadas']} baixadas, {d['inaptas_susp']} inaptas/susp "
                                       f"de {d['total']})", className="meta")])]
        if "idade_mediana" in res:
            pico = res.get("criacao_pico")
            extra = f" · pico de aberturas: {pico[1]} em {pico[0]}" if pico else ""
            filhos.append(html.Div(f"Idade mediana: {res['idade_mediana']} anos{extra}",
                                   className="meta"))
    if res.get("nichos"):
        filhos.append(html.Div("Nicho (natureza jurídica)", className="lbl"))
        filhos += [html.Div([html.Span(n[:30]), html.Span(f"  · {k}", className="meta")])
                   for n, k in res["nichos"]]
    if res.get("top_empresas"):
        filhos.append(html.Div("Maiores empresas", className="lbl"))
        filhos += [html.Div([html.Span(rot[:28]),
                             html.Span(f"  · {fmt_brl(cap)}" if cap is not None else "",
                                       className="meta")])
                   for rot, cap in res["top_empresas"][:6]]
    if res.get("donos_grupo"):
        filhos.append(html.Div("Donos do grupo (mais empresas)", className="lbl"))
        filhos += [html.Div([html.Span(nome[:28]), html.Span(f"  · {k} emp.", className="meta")])
                   for nome, k in res["donos_grupo"]]
    return filhos


def _card_no2(D, d):
    """Cartão do painel direito da aba 2 — empresa (PJ) ou pessoa (PF); vizinhos navegáveis."""
    code = rds.id_para_codigo(D.g, d["id"])
    if d.get("tipo") == "PF":
        info = dados_pessoa(D, code)
        filhos = [html.H1(info["rotulo"][:40]), html.Div(info["id"], className="meta"),
                  html.Div(f"Empresas em que é sócia ({len(info['empresas'])})", className="lbl")]
        filhos += [html.Button(f"{rot[:28]} · {q}", id={"type": "rel2", "code": nid},
                               className="rel", n_clicks=0)
                   for nid, rot, q in info["empresas"][:40]] or [html.Div("—", className="meta")]
        return filhos
    info = dados_empresa(D, code)
    filhos = [html.H1(info["rotulo"][:40]), html.Div(info["id"], className="meta")]
    if "capital" in info:
        filhos += [html.Div("Capital social", className="lbl"), html.Div(fmt_brl(info["capital"])),
                   html.Div("Natureza jurídica", className="lbl"), html.Div(info["natureza"]),
                   html.Div("Porte", className="lbl"), html.Div(info["porte"])]
    filhos += _bloco_estab(info)
    filhos.append(html.Div(f"Donos / sócios ({len(info['donos'])})", className="lbl"))
    filhos += [html.Button(f"{nome[:26]} · {qual}", id={"type": "rel2", "code": nid},
                           className="rel", n_clicks=0)
               for nome, qual, nid in info["donos"]] or [html.Div("—", className="meta")]
    filhos.append(html.Div(f"Empresas relacionadas ({len(info['relacionadas'])})", className="lbl"))
    filhos += [html.Button(f"{rot[:26]} ({p})", id={"type": "rel2", "code": nid},
                           className="rel", n_clicks=0)
               for nid, rot, p in info["relacionadas"]] or [html.Div("—", className="meta")]
    return filhos


def main():
    D = init_data()
    app = build_app(D)
    app.run(debug=False, port=8050)


if __name__ == "__main__":
    main()
