# Estrutura das Tabelas — Receita Federal

Os arquivos não possuem cabeçalho. As colunas seguem posição fixa conforme o layout oficial.

---

## Conceito Fundamental: CNPJ = Estabelecimento

Um CNPJ completo (14 dígitos) identifica um **estabelecimento**, não uma empresa. A mesma empresa pode ter vários CNPJs — um para a sede (matriz) e um para cada filial.

```
Empresa "Grupo XYZ Ltda"
├── 12.345.678/0001-90  ← matriz (São Paulo)
├── 12.345.678/0002-71  ← filial (Rio de Janeiro)
└── 12.345.678/0003-52  ← filial (Belo Horizonte)
```

Os 8 primeiros dígitos (`12.345.678`) são compartilhados pelos três estabelecimentos — esse é o **CNPJ básico**, a chave que representa a empresa como um todo.

Essa distinção afeta diretamente como os dados estão organizados:

- A tabela **Empresas** opera no nível do CNPJ básico (uma linha por empresa)
- A tabela **Estabelecimentos** opera no nível do CNPJ completo (uma linha por estabelecimento)
- A tabela **Socios** é vinculada ao CNPJ básico — um sócio é sócio da **empresa**, não de um estabelecimento específico. Isso significa que o mesmo QSA vale para a matriz e todas as filiais

---

## Empresas

Contém os dados cadastrais da **pessoa jurídica** (nível do CNPJ básico — 8 dígitos).

| # | Coluna | Tipo | Descrição |
|---|---|---|---|
| 0 | `CNPJ_BASICO` | str(8) | Primeiros 8 dígitos do CNPJ |
| 1 | `RAZAO_SOCIAL` | str | Nome legal da empresa |
| 2 | `NATUREZA_JURIDICA` | str(4) | Código da natureza jurídica → tabela `Naturezas` |
| 3 | `QUALIFICACAO_RESPONSAVEL` | str(2) | Código de qualificação do responsável → tabela `Qualificacoes` |
| 4 | `CAPITAL_SOCIAL` | str | Capital social declarado (vírgula como separador decimal) |
| 5 | `PORTE_EMPRESA` | str(2) | `00`=Não informado, `01`=MEI, `03`=EPP, `05`=Demais |
| 6 | `ENTE_FEDERATIVO_RESPONSAVEL` | str | Preenchido apenas para órgãos públicos |

```python
COLUNAS_EMPRESAS = [
    "CNPJ_BASICO", "RAZAO_SOCIAL", "NATUREZA_JURIDICA",
    "QUALIFICACAO_RESPONSAVEL", "CAPITAL_SOCIAL",
    "PORTE_EMPRESA", "ENTE_FEDERATIVO_RESPONSAVEL",
]
```

---

## Estabelecimentos

Contém os dados de cada **estabelecimento** (matriz ou filial). Um CNPJ básico pode ter vários estabelecimentos.

| # | Coluna | Tipo | Descrição |
|---|---|---|---|
| 0 | `CNPJ_BASICO` | str(8) | Primeiros 8 dígitos — chave de join com Empresas |
| 1 | `CNPJ_ORDEM` | str(4) | `0001` = matriz; demais = filiais |
| 2 | `CNPJ_DV` | str(2) | Dígitos verificadores |
| 3 | `IDENTIFICADOR_MATRIZ_FILIAL` | str(1) | `1`=Matriz, `2`=Filial |
| 4 | `NOME_FANTASIA` | str | Nome de fantasia (pode ser vazio) |
| 5 | `SITUACAO_CADASTRAL` | str(2) | `01`=Nula, `02`=Ativa, `03`=Suspensa, `04`=Inapta, `08`=Baixada |
| 6 | `DATA_SITUACAO_CADASTRAL` | str(8) | Formato `YYYYMMDD` |
| 7 | `MOTIVO_SITUACAO_CADASTRAL` | str(2) | Código do motivo → tabela `Motivos` |
| 8 | `NOME_CIDADE_EXTERIOR` | str | Preenchido para estabelecimentos no exterior |
| 9 | `PAIS` | str(3) | Código do país → tabela `Paises` |
| 10 | `DATA_INICIO_ATIVIDADE` | str(8) | Formato `YYYYMMDD` |
| 11 | `CNAE_FISCAL_PRINCIPAL` | str(7) | Código CNAE principal → tabela `Cnaes` |
| 12 | `CNAE_FISCAL_SECUNDARIA` | str | Lista de CNAEs secundários separados por vírgula |
| 13 | `TIPO_LOGRADOURO` | str | Rua, Avenida, etc. |
| 14 | `LOGRADOURO` | str | Nome da rua |
| 15 | `NUMERO` | str | Número do endereço |
| 16 | `COMPLEMENTO` | str | Complemento |
| 17 | `BAIRRO` | str | Bairro |
| 18 | `CEP` | str(8) | CEP sem formatação |
| 19 | `UF` | str(2) | Unidade federativa |
| 20 | `MUNICIPIO` | str(4) | Código do município → tabela `Municipios` |
| 21 | `DDD_1` | str | DDD do telefone 1 |
| 22 | `TELEFONE_1` | str | Telefone 1 |
| 23 | `DDD_2` | str | DDD do telefone 2 |
| 24 | `TELEFONE_2` | str | Telefone 2 |
| 25 | `DDD_FAX` | str | DDD do fax |
| 26 | `FAX` | str | Fax |
| 27 | `CORREIO_ELETRONICO` | str | E-mail |
| 28 | `SITUACAO_ESPECIAL` | str | Descrição de situação especial (raro) |
| 29 | `DATA_SITUACAO_ESPECIAL` | str(8) | Formato `YYYYMMDD` |

```python
COLUNAS_ESTABELECIMENTOS = [
    "CNPJ_BASICO", "CNPJ_ORDEM", "CNPJ_DV", "IDENTIFICADOR_MATRIZ_FILIAL",
    "NOME_FANTASIA", "SITUACAO_CADASTRAL", "DATA_SITUACAO_CADASTRAL",
    "MOTIVO_SITUACAO_CADASTRAL", "NOME_CIDADE_EXTERIOR", "PAIS",
    "DATA_INICIO_ATIVIDADE", "CNAE_FISCAL_PRINCIPAL", "CNAE_FISCAL_SECUNDARIA",
    "TIPO_LOGRADOURO", "LOGRADOURO", "NUMERO", "COMPLEMENTO", "BAIRRO",
    "CEP", "UF", "MUNICIPIO", "DDD_1", "TELEFONE_1", "DDD_2", "TELEFONE_2",
    "DDD_FAX", "FAX", "CORREIO_ELETRONICO", "SITUACAO_ESPECIAL",
    "DATA_SITUACAO_ESPECIAL",
]
```

---

## Socios (QSA)

Contém o Quadro de Sócios e Administradores de cada empresa. O vínculo é com o **CNPJ básico** — ou seja, um sócio é sócio da empresa inteira, e esse vínculo se estende implicitamente à matriz e a todas as filiais. Não existe na base um campo indicando em qual estabelecimento específico o sócio atua.

| # | Coluna | Tipo | Descrição |
|---|---|---|---|
| 0 | `CNPJ_BASICO` | str(8) | Empresa à qual o sócio pertence |
| 1 | `IDENTIFICADOR_SOCIO` | str(1) | `1`=PJ, `2`=PF, `3`=Estrangeiro |
| 2 | `NOME_SOCIO` | str | Nome do sócio/administrador |
| 3 | `CPF_CNPJ_SOCIO` | str | CPF (mascarado: `***XXXXXX**`) ou CNPJ do sócio |
| 4 | `QUALIFICACAO_SOCIO` | str(2) | Código → tabela `Qualificacoes` |
| 5 | `DATA_ENTRADA_SOCIEDADE` | str(8) | Formato `YYYYMMDD` |
| 6 | `PAIS` | str(3) | País do sócio → tabela `Paises` |
| 7 | `REPRESENTANTE_LEGAL` | str | CPF do representante legal (mascarado) |
| 8 | `NOME_REPRESENTANTE` | str | Nome do representante legal |
| 9 | `QUALIFICACAO_REPRESENTANTE_LEGAL` | str(2) | Código → tabela `Qualificacoes` |
| 10 | `FAIXA_ETARIA` | str(1) | `1`=0-12, `2`=13-20, `3`=21-30, `4`=31-40, `5`=41-50, `6`=51-60, `7`=61-70, `8`=71-80, `9`=81+, `0`=Não informado |

```python
COLUNAS_SOCIOS = [
    "CNPJ_BASICO", "IDENTIFICADOR_SOCIO", "NOME_SOCIO", "CPF_CNPJ_SOCIO",
    "QUALIFICACAO_SOCIO", "DATA_ENTRADA_SOCIEDADE", "PAIS",
    "REPRESENTANTE_LEGAL", "NOME_REPRESENTANTE",
    "QUALIFICACAO_REPRESENTANTE_LEGAL", "FAIXA_ETARIA",
]
```

---

## Tabelas Auxiliares

Todas têm formato simples: `CODIGO;DESCRICAO`.

| Arquivo | Colunas | Uso |
|---|---|---|
| `Cnaes.zip` | `CODIGO`, `DESCRICAO` | Descrição da atividade econômica |
| `Naturezas.zip` | `CODIGO`, `DESCRICAO` | Ex: "2062 – Sociedade Empresária Limitada" |
| `Qualificacoes.zip` | `CODIGO`, `DESCRICAO` | Ex: "49 – Sócio-Administrador" |
| `Municipios.zip` | `CODIGO`, `DESCRICAO` | Código IBGE → nome do município |
| `Paises.zip` | `CODIGO`, `DESCRICAO` | Código → nome do país |
| `Motivos.zip` | `CODIGO`, `DESCRICAO` | Motivo de baixa/inaptidão |

```python
def ler_tabela_auxiliar(caminho_zip):
    with zipfile.ZipFile(caminho_zip) as z:
        with z.open(z.namelist()[0]) as f:
            return pd.read_csv(
                f, sep=";", encoding="latin1", header=None,
                names=["CODIGO", "DESCRICAO"], dtype=str
            ).set_index("CODIGO")["DESCRICAO"].to_dict()
```
