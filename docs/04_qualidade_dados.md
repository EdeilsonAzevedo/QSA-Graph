# Qualidade e Cuidados ao Usar os Dados

## CPF Mascarado — Principal Limitação para Grupos Societários

O campo `CPF_CNPJ_SOCIO` em **Socios** exibe o CPF de pessoas físicas no formato:

```
***XXXXXX**
```

Apenas 6 dígitos centrais são visíveis. Isso significa que **não é possível identificar univocamente uma pessoa física** pelo CPF nos dados abertos.

**Impacto direto**: duas ocorrências de `***123456**` podem ser pessoas diferentes. A única forma de deduplicar é via combinação de nome + faixa etária + histórico de vínculos.

**Alternativa**: usar o `NOME_SOCIO` como identificador aproximado após normalização (ver abaixo).

---

## Normalização de Nomes

Nomes de sócios vêm com inconsistências:

| Problema | Exemplo |
|---|---|
| Acentuação vs sem acento | `JOÃO SILVA` vs `JOAO SILVA` |
| Abreviações | `J. SILVA` vs `JOSE SILVA` |
| Ordem das palavras | `SILVA JOSE` vs `JOSE SILVA` |
| Espaços extras | `JOSE  SILVA` |
| Encoding incorreto | `JOSÃ© SILVA` (Latin-1 lido como UTF-8) |

**Normalização recomendada**:

```python
import unicodedata
import re

def normalizar_nome(nome: str) -> str:
    if not isinstance(nome, str):
        return ""
    nome = nome.upper().strip()
    nome = unicodedata.normalize("NFKD", nome)
    nome = "".join(c for c in nome if not unicodedata.combining(c))
    nome = re.sub(r"\s+", " ", nome)
    return nome
```

Para deduplicação mais robusta, considerar **similaridade fonética** (ex: `jellyfish.jaro_winkler`) ou **LLMs** para casos ambíguos.

---

## Encoding Latin-1

Os arquivos da Receita Federal são codificados em **ISO-8859-1 (Latin-1)**, não UTF-8.

Ler sem especificar encoding causa erros ou caracteres corrompidos:

```python
# ERRADO — pode gerar UnicodeDecodeError ou lixo
pd.read_csv(arquivo, sep=";")

# CORRETO
pd.read_csv(arquivo, sep=";", encoding="latin1")
```

---

## Datas com Valor `00000000`

Campos de data (formato `YYYYMMDD`) podem conter `00000000` quando não preenchidos. Tratar antes de converter para datetime:

```python
def parse_data(s: str):
    if s in ("00000000", "", None):
        return None
    try:
        return pd.to_datetime(s, format="%Y%m%d", errors="coerce")
    except Exception:
        return None
```

---

## Zeros à Esquerda em CNPJs e CPFs

CNPJs e CPFs são strings com zeros à esquerda significativos:

- CNPJ_BASICO: sempre 8 dígitos (`00123456`)
- CNPJ completo: sempre 14 dígitos (`00123456000195`)

Se lido como número, `00123456` vira `123456`. Solução:

```python
df = pd.read_csv(arquivo, dtype=str)  # sempre ler como string
df["CNPJ_BASICO"] = df["CNPJ_BASICO"].str.zfill(8)
```

---

## Razão Social ≠ Nome Fantasia ≠ Nome do Estabelecimento

| Campo | Tabela | Significado |
|---|---|---|
| `RAZAO_SOCIAL` | Empresas | Nome legal registrado |
| `NOME_FANTASIA` | Estabelecimentos | Nome comercial (pode ser vazio) |
| `NOME_SOCIO` | Socios | Como o sócio está registrado (não é o mesmo que razão social da holding) |

Para busca por nome empresarial, consultar ambos `RAZAO_SOCIAL` e `NOME_FANTASIA`.

---

## Códigos sem JOIN com Tabelas Auxiliares

Campos como `MUNICIPIO`, `CNAE_FISCAL_PRINCIPAL`, `NATUREZA_JURIDICA` e `QUALIFICACAO_SOCIO` armazenam **códigos numéricos**. Sem as tabelas auxiliares correspondentes, são ilegíveis.

```python
# Sem JOIN:
# MUNICIPIO = "3550308"  →  ???

# Com JOIN:
# MUNICIPIO = "3550308"  →  "SAO PAULO"
```

Sempre baixar e mapear as tabelas `Municipios.zip`, `Cnaes.zip`, `Qualificacoes.zip` e `Naturezas.zip`.

---

## Situação Cadastral: Não Filtrar Apenas Ativas

Para análise de grupos econômicos, empresas **inativas ou baixadas** ainda são relevantes:

- Uma empresa baixada pode ter transferido sócios para outra empresa do grupo
- Padrões históricos de criação e encerramento de empresas podem revelar comportamento intencional

Recomendação: manter todas as situações no grafo e usar a situação como atributo do nó, não como filtro de exclusão.

Códigos de `SITUACAO_CADASTRAL`:

| Código | Descrição |
|---|---|
| `01` | Nula |
| `02` | Ativa |
| `03` | Suspensa |
| `04` | Inapta |
| `08` | Baixada |

---

## Volume Real vs Amostra

| Métrica | Amostra (prototipagem) | Dados Completos (2026) |
|---|---|---|
| CNPJs | 500 | ~60 milhões |
| Registros QSA | 1.507 | ~20 milhões |
| Tamanho em disco (CSV) | < 200 KB | ~15-20 GB |

Scripts que funcionam na amostra podem não escalar. Para produção:
- Usar DuckDB ou PySpark para consultas
- Indexar `CNPJ_BASICO` antes de JOINs
- Processar em chunks (`chunksize=500_000` no pandas)

---

## Sócios Estrangeiros

Quando `IDENTIFICADOR_SOCIO == '3'` (estrangeiro), o campo `CPF_CNPJ_SOCIO` pode estar vazio ou conter um identificador estrangeiro não padronizado. O campo `PAIS` indica o país de origem.

Para grupos internacionais, a rastreabilidade é limitada — o vínculo termina no sócio estrangeiro sem continuação nos dados da Receita Federal.
