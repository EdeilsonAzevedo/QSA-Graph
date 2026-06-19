# Obtenção dos Dados — Receita Federal

## Fonte Oficial

Os dados públicos do CNPJ são disponibilizados mensalmente pela Receita Federal no endereço:

```
https://arquivos.receitafederal.gov.br/
```

Navegação no site: **Dados > Cadastros > CNPJ > 2026-05** (diretório mais recente em maio/2026).

O diretório está organizado por ano-mês. Cada atualização substitui a anterior — não há histórico de versões anteriores no servidor.

## Arquivos Disponíveis

| Categoria | Conteúdo | Total comprimido |
|---|---|---|
| `Empresas*.zip` | Dados cadastrais básicos da PJ | ~1,5 GB |
| `Estabelecimentos*.zip` | Filiais, endereço, situação cadastral | ~3,5 GB |
| `Socios*.zip` | Quadro de Sócios e Administradores (QSA) | ~700 MB |
| `Simples*.zip` | Adesão ao Simples Nacional / MEI | ~300 MB |
| Tabelas auxiliares | CNAE, Naturezas, Qualificações, Municípios, Países, Motivos | < 10 MB |
| **Total** | | **~7 GB** |

Cada categoria pode ser dividida em múltiplos arquivos numerados (`Empresas0.zip`, `Empresas1.zip`, ...). Verifique quantos existem no diretório antes de rodar o download.

> **Para análise de grupos econômicos**: os arquivos prioritários são **Empresas**, **Estabelecimentos** e **Socios**. Os demais são tabelas de apoio para enriquecer os dados com descrições legíveis.

## Estimativa de Volume (dados completos)

- ~60 milhões de CNPJs ativos e inativos
- ~20 milhões de registros no QSA
- Total descomprimido: ~25-30 GB

Para prototipagem, recomenda-se trabalhar com uma amostra ou filtrar por UF/CNAE específico após o download.

---

## Script de Download

O script abaixo faz o download dos arquivos principais com barra de progresso. Requer `requests` e `tqdm`.

```bash
pip install requests tqdm
```

```python
import os
import requests
from tqdm import tqdm

BASE_URL = "https://arquivos.receitafederal.gov.br/dados/cnpj/dados_abertos_cnpj/2026-05/"

ARQUIVOS = [
    "Empresas0.zip",
    "Socios0.zip",
    "Cnaes.zip",
    "Naturezas.zip",
    "Qualificacoes.zip",
    "Municipios.zip",
    "Paises.zip",
]

DESTINO = "./dados_brutos/"
os.makedirs(DESTINO, exist_ok=True)


def download(nome_arquivo):
    url = BASE_URL + nome_arquivo
    destino = os.path.join(DESTINO, nome_arquivo)

    if os.path.exists(destino):
        print(f"Já existe: {nome_arquivo}")
        return

    print(f"Baixando: {nome_arquivo}")
    resp = requests.get(url, stream=True, timeout=60)
    resp.raise_for_status()

    total = int(resp.headers.get("content-length", 0))
    with open(destino, "wb") as f, tqdm(total=total, unit="B", unit_scale=True) as barra:
        for chunk in resp.iter_content(chunk_size=8192):
            f.write(chunk)
            barra.update(len(chunk))


for arquivo in ARQUIVOS:
    download(arquivo)

print("Download concluído.")
```

---

## Descompactação e Leitura

Os ZIPs contêm CSVs sem cabeçalho, separados por `;`, encoding **Latin-1** (ISO-8859-1).

```python
import zipfile
import pandas as pd

# Exemplo: lendo Socios
with zipfile.ZipFile("dados_brutos/Socios0.zip") as z:
    nome_csv = z.namelist()[0]
    with z.open(nome_csv) as f:
        df = pd.read_csv(
            f,
            sep=";",
            encoding="latin1",
            header=None,  # sem cabeçalho nos arquivos originais
            dtype=str,    # ler tudo como string para evitar perda de zeros à esquerda
        )
```

> Sempre use `dtype=str` na leitura inicial — CNPJs e CPFs têm zeros à esquerda que `pandas` remove se interpretar como número.

---

## Leitura Eficiente para Grandes Volumes

Para os arquivos maiores (Estabelecimentos), prefira leitura em chunks:

```python
chunks = pd.read_csv(
    arquivo,
    sep=";",
    encoding="latin1",
    header=None,
    dtype=str,
    chunksize=500_000,
)

for chunk in chunks:
    # processar cada pedaço
    pass
```

Ou usar DuckDB para consultas SQL diretas nos CSVs sem carregar tudo na memória:

```python
import duckdb

duckdb.sql("""
    SELECT * FROM read_csv_auto('dados_brutos/Socios0.zip', sep=';', encoding='latin1')
    LIMIT 10
""").df()
```
