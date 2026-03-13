# Estrutura do projeto
```
├─ dados_antigos
├── data
│  ├── final
│  ├── preprocessed
│  ├── raw
│  └── dicionario_de_dados.md
├─ design
├─ cboe_finance_scraper
│  ├── collect
│  │   └── crawler.py
│  ├── helpers
│  │   ├── save_data.py
│  │   └── validation_time.py
│  ├── config.py
│  └── main.py
├─ images
├─ notebooks
├─ references
├─ poetry.lock
├─ pyproject.toml
└── README.md
```

## dados_antigos
Esta pasta contém dados históricos que podem ser utilizados para referência ou comparação. São dados anteriores a 10/07/2024.

## data: 
Esta pasta contém os dados atuais. Dados a partir de 10/07/2024
  - **final**: Dados finais prontos para uso.
  - **preprocessed**: Dados pré-processados, prontos para serem transformados ou usados em modelos.
  - **raw**: Dados brutos, não processados.
  - **dicionario_de_dados.md**: Dicionário de dados que descreve o conteúdo dos arquivos de dados.

## design
Pasta dedicada ao design do projeto. Pode conter documentos de design, diagramas, etc.

## cboe_finance_scraper
Esta pasta contém o código principal para coletar os valores da ações das empresas.

## collect
Módulo responsável pela coleta de dados.

- **crawler.py**: Script que contém a lógica para coletar dados do CBOE.

### helpers
Módulo contendo funções auxiliares para suportar o projeto.
- **save_data.py**: Script para salvar dados coletados.
- **validation_time.py**: Script para validação temporal dos dados.

### Outros arquivos
- **config.py**: Arquivo de configuração para definir variáveis e parâmetros globais do projeto.
- **main.py**: Script principal que executa o fluxo de trabalho do projeto.

## images
Pasta para armazenar imagens usadas no projeto ou na documentação.

## notebooks
Pasta para armazenar notebooks Jupyter utilizados para análises, visualizações e experimentações.

## references
Pasta para armazenar referências, como artigos, documentos ou outros materiais de suporte.

## Arquivos de configuração e outros
- **poetry.lock**: Arquivo de bloqueio de dependências do Poetry.
- **pyproject.toml**: Arquivo de configuração do Poetry para gerenciar dependências do projeto.
- **README.md**: Arquivo README com informações gerais sobre o projeto.
