# Dados

Este diretório versiona apenas o que é leve e necessário:

| Arquivo | Conteúdo |
|---|---|
| `cnaes.csv`, `municipios.csv`, `naturezas.csv`, `paises.csv`, `qualificacoes.csv` | Tabelas auxiliares (código → descrição) |
| `qualificacoes_grupos.json`, `qualificacoes_pesos.json` | Agrupamento e pesos de papel dos sócios (força de vínculo) |
| `socios_amostra.csv`, `empresas_amostra.csv` | **Amostras** (primeiras ~20k linhas) para demonstração |

## Dados completos (não versionados)

Os arquivos grandes ficam fora do Git (ver `.gitignore`). Para rodar o pipeline completo, baixe da
Receita Federal — instruções e script em [`../docs/01_obtencao_dados.md`](../docs/01_obtencao_dados.md)
— e salve aqui como:

```
dados/socios.csv
dados/empresas.csv
dados/estabelecimentos.csv
```

Layout das tabelas e cuidados de leitura (encoding latin-1, `;`, zeros à esquerda, CPF mascarado)
em [`../docs/02_estrutura_tabelas.md`](../docs/02_estrutura_tabelas.md) e
[`../docs/04_qualidade_dados.md`](../docs/04_qualidade_dados.md).
