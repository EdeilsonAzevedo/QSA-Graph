"""Visualização interativa da rede de sócios (Dash + dash-cytoscape).

Estratégia: o grafo é carregado UMA vez na memória (rds.carregar_grafo, ~2-3s / ~1 GB) e
fica residente no processo. Cada clique num nó dispara uma consulta de vizinhança 1-salto
via índice CSR do cache (fatia de array, sem varrer o grafo) e os novos nós/arestas são
mesclados ao grafo já desenhado — expansão incremental.

Rodar:  .venv/bin/python src/app_dash.py     (abrir http://localhost:8050)
"""
import sys
from pathlib import Path

import numpy as np
from dash import Dash, html, dcc, Input, Output, State, no_update
import dash_cytoscape as cyto

sys.path.insert(0, str(Path(__file__).resolve().parent))
import redesocios as rds

# --------------------------------------------------------------------------- #
# Grafo residente (carregado uma vez no import)
# --------------------------------------------------------------------------- #
print("carregando grafo na memória...", flush=True)
G = rds.carregar_grafo()
TAM_COMP = np.bincount(G.comp).astype(np.int64)   # tamanho de cada componente, 1x
print(f"pronto: {G.n:,} nós, {len(G.src):,} arestas", flush=True)

LIMITE = 100   # teto de vizinhos por expansão (corta hubs que travam o navegador)


# --------------------------------------------------------------------------- #
# Helpers de consulta — reusam o CSR bidirecional de redesocios
# --------------------------------------------------------------------------- #
def no_data(code: int) -> dict:
    """`data` de um nó Cytoscape com os metadados do cache."""
    c = int(code)
    return {
        "id": str(G.nodes[c]),
        "rotulo": str(G.rotulo[c]),
        "tipo": "PJ" if G.tipo_pj[c] else "PF",
        "grau": int(G.grau[c]),                # nº de empresas em que é sócio
        "comp": int(G.comp[c]),
        "comp_tam": int(TAM_COMP[G.comp[c]]),  # tamanho do grupo a que pertence
    }


def elementos_vizinhanca(code: int, limite: int = LIMITE) -> list:
    """Lista de elementos Cytoscape (nós + arestas) da vizinhança 1-salto de `code`.

    Une arestas onde o nó é SÓCIO (eid_out) e onde é EMPRESA (eid_in); ordena vizinhos
    por grau crescente (vínculos menos "promíscuos" primeiro) e corta em `limite`.
    """
    c = int(code)
    e_out = G.eid_out[G.indptr_out[c]:G.indptr_out[c + 1]]   # c é sócio  -> empresas
    e_in = G.eid_in[G.indptr_in[c]:G.indptr_in[c + 1]]       # c é empresa -> sócios
    incid = np.concatenate([e_out, e_in])

    s, t = G.src[incid], G.dst[incid]
    outro = np.where(s == c, t, s)
    ordem = np.argsort(G.grau[outro], kind="stable")
    incid = incid[ordem][:limite]

    els = [{"data": no_data(c)}]
    vistos = {c}
    for e in incid.tolist():
        a, b = int(G.src[e]), int(G.dst[e])
        for v in (a, b):
            if v not in vistos:
                vistos.add(v)
                els.append({"data": no_data(v)})
        els.append({"data": {
            "id": f"e{e}",
            "source": str(G.nodes[a]),
            "target": str(G.nodes[b]),
            "qualificacao": G.qual_desc.get(int(G.qual[e]), str(int(G.qual[e]))),
            "tipo_socio": rds.TIPO_SOCIO.get(str(int(G.ident[e])), "?"),
        }})
    return els


def resolver(seed: str):
    """seed (CNPJ/CPF cru ou 'PJ:'/'PF:') -> (code, None) ou (None, msg_erro)."""
    try:
        return rds.id_para_codigo(G, seed.strip()), None
    except KeyError:
        return None, f"Nó não encontrado: {seed}"


def mesclar(atuais: list, novos: list) -> list:
    """Une elementos preservando os já desenhados (dedup por id de nó / aresta)."""
    vistos = {el["data"]["id"] for el in atuais}
    saida = list(atuais)
    for el in novos:
        if el["data"]["id"] not in vistos:
            vistos.add(el["data"]["id"])
            saida.append(el)
    return saida


# --------------------------------------------------------------------------- #
# Estilo do grafo
# --------------------------------------------------------------------------- #
STYLESHEET = [
    {"selector": "node", "style": {
        "label": "data(rotulo)", "font-size": "8px", "color": "#ddd",
        "text-wrap": "ellipsis", "text-max-width": "90px",
        "width": "mapData(grau, 1, 50, 12, 48)",
        "height": "mapData(grau, 1, 50, 12, 48)"}},
    {"selector": '[tipo = "PJ"]', "style": {"background-color": "#4f9dde", "shape": "round-rectangle"}},
    {"selector": '[tipo = "PF"]', "style": {"background-color": "#e0883a", "shape": "ellipse"}},
    {"selector": "[?semente]", "style": {"border-width": 3, "border-color": "#fff"}},
    {"selector": "node:selected", "style": {"border-width": 3, "border-color": "#f5d442"}},
    {"selector": "edge", "style": {
        "width": 1, "line-color": "#666", "curve-style": "bezier",
        "target-arrow-shape": "triangle", "target-arrow-color": "#666",
        "arrow-scale": 0.7}},
]

# --------------------------------------------------------------------------- #
# App
# --------------------------------------------------------------------------- #
app = Dash(__name__)
app.title = "Rede de Sócios"

app.layout = html.Div(style={"display": "flex", "height": "100vh", "margin": 0,
                             "fontFamily": "system-ui, sans-serif", "background": "#1e1e1e"}, children=[
    # painel lateral
    html.Div(style={"width": "300px", "padding": "16px", "background": "#252526",
                    "color": "#ddd", "overflowY": "auto"}, children=[
        html.H3("Rede de Sócios", style={"marginTop": 0}),
        dcc.Input(id="busca", type="text", placeholder="CNPJ básico, CPF (6 díg) ou PJ:/PF:…",
                  debounce=True, style={"width": "100%", "padding": "6px", "boxSizing": "border-box"}),
        html.Button("Buscar", id="btn", n_clicks=0,
                    style={"marginTop": "8px", "width": "100%", "padding": "6px"}),
        html.Div(id="aviso", style={"marginTop": "10px", "fontSize": "12px", "color": "#e0883a"}),
        html.Hr(style={"borderColor": "#444"}),
        html.Div("Clique num nó para expandir.", style={"fontSize": "12px", "color": "#999"}),
        html.Div(id="detalhe", style={"marginTop": "10px", "fontSize": "13px"}),
        html.Hr(style={"borderColor": "#444"}),
        html.Div([html.Span("■ ", style={"color": "#4f9dde"}), "Empresa (PJ)  ",
                  html.Span("● ", style={"color": "#e0883a"}), "Pessoa (PF)"],
                 style={"fontSize": "11px", "color": "#999"}),
    ]),
    # canvas
    cyto.Cytoscape(
        id="grafo",
        elements=[],
        stylesheet=STYLESHEET,
        layout={"name": "cose", "animate": False, "nodeRepulsion": 8000, "idealEdgeLength": 80},
        style={"flex": 1, "height": "100vh"},
    ),
])


# --------------------------------------------------------------------------- #
# Callbacks
# --------------------------------------------------------------------------- #
@app.callback(
    Output("grafo", "elements"),
    Output("aviso", "children"),
    Input("btn", "n_clicks"),
    Input("busca", "n_submit"),
    Input("grafo", "tapNodeData"),
    State("busca", "value"),
    State("grafo", "elements"),
    prevent_initial_call=True,
)
def atualizar(_n, _s, no_clicado, busca, atuais):
    from dash import ctx
    gatilho = ctx.triggered_id

    # clique num nó: expande e mescla no que já está desenhado
    if gatilho == "grafo" and no_clicado:
        code, erro = resolver(no_clicado["id"])
        if erro:
            return no_update, erro
        novos = elementos_vizinhanca(code)
        return mesclar(atuais or [], novos), ""

    # busca: começa um grafo novo a partir da semente
    if not busca:
        return no_update, "Digite um CNPJ ou CPF."
    code, erro = resolver(busca)
    if erro:
        return [], erro
    info = no_data(code)
    aviso = ""
    if info["comp_tam"] > 5000:
        aviso = (f"⚠ Este nó pertence a um grupo de {info['comp_tam']:,} nós — "
                 f"expanda aos poucos pelos cliques, não tente abrir tudo.")
    return elementos_vizinhanca(code), aviso


@app.callback(
    Output("detalhe", "children"),
    Input("grafo", "tapNodeData"),
    prevent_initial_call=True,
)
def detalhe(d):
    if not d:
        return ""
    return html.Div([
        html.B(d["rotulo"]), html.Br(),
        html.Span(f"{d['tipo']} · {d['id']}", style={"color": "#999"}), html.Br(),
        f"Vínculos (grau): {d['grau']:,}", html.Br(),
        f"Grupo (componente): {d['comp_tam']:,} nós",
    ])


if __name__ == "__main__":
    app.run(debug=False, port=8050)
