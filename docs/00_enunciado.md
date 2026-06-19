# Enunciado do Projeto (Stone) — Identificação de Grupos Societários

> Extraído de `stone_socios_enunciado.docx`. Documento de referência do problema e dos resultados esperados.

## Proposta de Projeto: Identificação de Grupos Societários e Redes de Relacionamento

### 1. Contexto e Justificativa

Esta proposta detalha o desafio técnico para o Workshop de Soluções Matemáticas para Problemas Industriais, a partir de problemas interessantes para a Stone. O objetivo é resolver a complexidade da identificação de grupos econômicos reais a partir de dados públicos, um problema crítico para a análise de risco de crédito e conformidade.

#### 1.1. Motivação e Importância para Crédito

A identificação precisa de grupos econômicos é um pilar fundamental para a estabilidade e eficiência de instituições financeiras. No contexto de concessão de crédito, saber quem "são os mesmos donos" é crucial por diversos motivos:

- Risco de Contágio: A saúde financeira de uma empresa está intrinsecamente ligada às outras empresas do mesmo grupo. A falência ou inadimplência de uma unidade pode gerar um efeito dominó, comprometendo a capacidade de pagamento de todas as entidades relacionadas.

- Limite de Exposição (Concentração): Instituições precisam monitorar a exposição total a um único grupo econômico para evitar concentração excessiva de risco. Sem a visão de grupo, um banco pode emprestar valores altos para várias empresas diferentes sem perceber que, na prática, está altamente exposto a um único tomador de decisão.

- Alavancagem Oculta: Grupos podem utilizar estruturas complexas de participações para mascarar o endividamento real, movendo dívidas entre CNPJs. A visão consolidada permite enxergar o patrimônio e a dívida real do ecossistema.

- Garantias Cruzadas e Fraudes: Identificar grupos ajuda a validar a legitimidade de garantias e a prevenir fraudes onde empresas "limpas" são usadas para obter crédito que será desviado para empresas "sujas" ou insolventes do mesmo grupo.

### 2. Descrição do Problema

A base de dados aberta da Receita Federal permite mapear relações entre CNPJs e os seus quadros de sócios e administradores (QSA). No entanto, a simples ligação societária nem sempre indica uma unidade econômica real. Existem "ligações fracas" (como contadores em comum ou participações minoritárias passivas) que podem distorcer a análise de risco.

O desafio consiste em desenvolver um modelo matemático e computacional que distingua grupos societários efetivos de meras coincidências administrativas.

### 3. Objetivos do Projeto

- Mapeamento de Redes: Construir um grafo de relacionamentos entre empresas e indivíduos.

- Definição de Força de Vínculo: Criar uma métrica para ponderar a relevância de cada aresta no grafo.

- Identificação de Agrupamentos: Aplicar algoritmos de detecção de comunidades para delimitar grupos econômicos.

- Enriquecimento de Dados: Validar os grupos através de fontes de dados de atividade econômica real.

### 4. Pontos de Exploração Sugeridos

#### 4.1. Uso de LLMs para Categorização e Limpeza

Muitas vezes, o campo "Nome Fantasia" ou a descrição do CNAE (Classificação Nacional de Atividades Econômicas) contém variações que dificultam o agrupamento. Propõe-se o uso de Modelos de Linguagem de Larga Escala (LLMs) para:

- Padronização: Identificar que nomes fantasia diferentes pertencem à mesma marca ou grupo econômico (ex: "Posto do João" e "João Combustíveis").

- Categorização Semântica: Inferir a atividade real da empresa além do código CNAE estático, utilizando o nome e o contexto do mercado.

#### 4.2. Integração de Dados Externos e Exploração Adicional

Para confirmar se as empresas de um grupo operam de fato em conjunto, o projeto deve explorar fontes que evidenciem atividade comercial e jurídica compartilhada:

- Contratos com o Setor Público: Analisar se empresas diferentes do mesmo grupo concorrem juntas, se dividem contratos públicos ou se compartilham os mesmos prepostos em licitações.

- Fluxo de Notas Fiscais: Utilizar dados de compras públicas (Open Data de NFs de estados como Paraíba ou Bahia) para identificar se o fluxo financeiro segue padrões de grupos econômicos ou se há transações intensas entre as partes (intercompany).

- Processos Judiciais: Cruzar dados de tribunais (Justiça do Trabalho e Cível) para identificar empresas que são rés em processos comuns ou onde o juiz já reconheceu a existência de "grupo econômico" para fins de execução de dívidas.

- Dados Patrimoniais e Imobiliários: Investigar endereços comuns em registros de imóveis ou bases municipais (IPTU), o que frequentemente revela o uso de uma mesma sede para diversas entidades do grupo.

- Web Scraping de Marcas e Redes Sociais: Explorar se empresas distintas compartilham o mesmo site institucional, perfis em redes sociais ou canais de atendimento, o que indica uma unidade de marca e gestão.

### 5. Metodologia Proposta

- Ingestão: Processamento da base CNPJ/Sócios da Receita Federal.

- Modelagem em Grafos: Utilização de bibliotecas como NetworkX ou PyG (PyTorch Geometric) para representar as entidades.

- Processamento de Linguagem Natural: Pipeline de LLM para tratamento de nomes e ramos de atividade.

- Análise Topológica: Cálculo de centralidade, densidade e modularidade para segmentar o grafo.

### 6. Resultados Esperados

- Motor de Identificação: Um protótipo de algoritmo capaz de criar e classificar grupos econômicos com base na força dos vínculos.

- Insights Analíticos: Relatório de padrões detectados, incluindo a identificação de "hubs" de risco, setores com alta concentração de conglomerados e tipologias de redes de empresas de fachada ou ocultação patrimonial.

- Painel de Visualização: Visualizações interativas (grafos) das redes societárias mais complexas, permitindo a navegação por camadas de relacionamento.

- Relatório Técnico: Documentação fundamentando a metodologia matemática utilizada para a filtragem de ruído e a atribuição de pesos às conexões no grafo.

Documento base: Ata de Reunião de 22 de Abril de 2026.