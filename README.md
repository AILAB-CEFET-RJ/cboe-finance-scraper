# Cboe Finance Scraper — coletor v2

Coleta observações das páginas públicas do Book Viewer, com navegador
persistente, parsing por campos e journal SQLite transacional. Não envia
ordens nem executa estratégias de investimento. A coleta de dados é separada
do pipeline experimental de RL.

O [guia da Tauri](docs/tauri.md) explica como iniciar e verificar uma
sessão acompanhada com `session`, `verify` e `inventory`. A [proposta de
operação contínua](docs/operacao-continua.md) define os critérios de
passagem e de entrega ao `rl-stock`. O agendamento diário permanece pendente.

A versão anterior está preservada no commit `d2a09cc6f7536999169cda0233c896131be6371a`.
Seu escritor diário e os helpers de MySQL/consolidação foram retirados do
caminho executável: as APIs antigas agora falham explicitamente antes de
acessar arquivos. Os Parquet anteriores não são modificados ou migrados.

## Instalação mínima

Ambientes testados com Python 3.11 em dezembro de 2026 incluem macOS com
Chrome e Ubuntu com Chromium na workstation02 (registro 080). Revalidar a
máquina escolhida antes do piloto. Criar ambiente
separado do usado nos experimentos de treinamento:

```bash
python3.11 -m venv ~/venvs/cboe-collector
~/venvs/cboe-collector/bin/python -m pip install -r requirements-collector.txt
~/venvs/cboe-collector/bin/python -m playwright install chromium
```

Executar os comandos seguintes na raiz deste repositório. Não são necessários
MySQL, credenciais, `.env`, Jupyter ou Selenium para o coletor v2. O
`pyproject.toml`/`poetry.lock` continuam incluindo ferramentas de análise legadas;
a instalação mínima contém somente o subconjunto de coleta. As dependências
principais e auxiliares desse subconjunto estão travadas para Python 3.11.

Se já houver Chrome instalado, `--browser-binary CAMINHO` permite usá-lo no
lugar do Chromium do Playwright. No Ubuntu o navegador precisa das bibliotecas
de sistema correspondentes; a instalação do binário pelo Playwright é feita
no usuário, sem alterar o ambiente de treinamento.

## Verificação sem coletar

```bash
~/venvs/cboe-collector/bin/python -m cboe_finance_scraper preflight --date 2026-12-21
```

O calendário nominal é **XNYS, sessões regulares em America/New_York**,
convertido explicitamente para UTC e São Paulo. Não representa a sessão
estendida inteira da Cboe. Considera feriados, mudanças de horário de verão,
encerramentos antecipados e fechamentos excepcionais incluídos na versão
travada de `exchange-calendars`.

O contrato inicial, em
`cboe_finance_scraper/collection/source_contract.toml`, conserva pendentes o
significado/fuso/data do marcador da fonte. A agregação por nível de preço
foi confirmada na regra 11.22(k), edição de 18/12/2026 do regulamento BZX.
São até cinco níveis por lado, não uma garantia de cinco níveis disponíveis.
BZX é conferido por captura e mapeado para MIC BATS com referência ISO.
Os campos pendentes precisam de evidência da fonte, não de um valor escolhido
para liberar a execução. Também é necessário registrar a incerteza do relógio
da máquina para o piloto. Não inferimos atraso de três horas nem atraso zero.

## Coleta diagnóstica curta

```bash
~/venvs/cboe-collector/bin/python -m cboe_finance_scraper collect \
  --output data/collection_v2/diagnostic_01 \
  --symbols AAPL,MSFT \
  --duration-seconds 60 \
  --interval-seconds 5
```

Um diagnóstico pode ser executado para verificar a infraestrutura mesmo sem
certificação temporal. Seu relatório mantém `pilot_day_accepted=false` e
`training_ready=false`. Fora do pregão ele não mede cobertura de uma sessão
regular. Uma consulta fora do horário não substitui dois pregões completos.

Por padrão, a seleção contém os **18 ativos do estudo**, não os 30 da antiga
lista em `config.py`. O parâmetro `--symbols` serve para diagnósticos.
As páginas são abertas uma vez e reutilizadas; navegações iniciais são limitadas
a três e leituras simultâneas a seis. O intervalo é uma agenda nominal, não
uma promessa de desempenho. Pontos atrasados/perdidos são contabilizados;
não se criam capturas retrospectivas para completar a grade.

A navegação usa o frontend oficial e seus pedidos normais. Não há cliente
alternativo para contornar HTTP 403, stealth, cookies pessoais ou resolução
automática de desafios. Páginas bloqueadas ou incompletas são registradas.

## Persistência e semântica

Cada diretório de execução contém:

- `captures.sqlite3`: metadados imutáveis, tentativas por ativo/ponto, capturas
  com HTML comprimido, estado bruto do visualizador, livro e negócios
  separados, respostas de rede comprimidas e eventos de execução;
- arquivos WAL/SHM do SQLite enquanto necessário e `.writer.lock`, com lease
  liberado pelo sistema operacional após interrupção;
- `report.json`: resumo derivado, escrito atomicamente ao terminar.

Cada tentativa é registrada antes da aquisição e finalizada em transação.
Uma falha num ativo não descarta os sucessos anteriores. Duas instâncias não
podem escrever na mesma campanha. Falhas ao abrir/ler um journal existente
são propagadas; nunca são tratadas como histórico vazio. O mesmo commit
pode ser repetido com o mesmo ID/conteúdo sem duplicar; conflito de conteúdo
é recusado. O journal é a fonte durável, não o JSON do relatório.

Os registros distinguem **agenda**, leitura do DOM, pedido/resposta observados
no navegador e marcador de atualização da fonte. Tempos da rede são obtidos
pelos eventos normais do Playwright, com os timings originais preservados.
O recebimento de uma página não é tratado como recebimento de uma nova
atualização do livro. Cada captura aponta para a resposta observada mais
recente e só a utiliza para idade de recebimento se seu conteúdo corresponder
ao estado exibido; um vínculo ausente/inconsistente não é aprovado.

Preços e quantidades são associados por nomes/classes e conferidos com o
estado estruturado do visualizador. A correspondência dos arrays desse estado
é explícita e versionada, a partir do JavaScript observado: livro
`[shares, price]`; negócios `[time, shares, price]`. Mudanças ou inconsistências
provocam rejeição com os dados brutos preservados.

`book_content_sha256` identifica conteúdo, **não** um evento ou renovação de
liquidez. IDs de captura/resposta são locais; `source_event_id` permanece
nulo quando a fonte não o oferece. O horário de negócio não recebe data,
fuso ou agressor inventados. Um livro sem mudanças não é necessariamente um
feed atrasado; a cronologia precisa ser interpretada conforme o contrato.

Esta saída ainda **não é um dataset pronto para treinamento**. Uma integração
com o pipeline experimental exigirá adaptador e contrato novos, sem substituir
os arquivos históricos por este esquema.

## Interrupção, retomada e relatório

Ctrl+C e SIGTERM solicitam encerramento e preservação das tentativas. SIGKILL
pode deixar tentativas iniciadas; a retomada as marca como interrompidas.
Os slots já passados não são executados novamente como se fossem históricos.
O processo publica progresso a cada 30 segundos.

```bash
~/venvs/cboe-collector/bin/python -m cboe_finance_scraper collect \
  --output data/collection_v2/diagnostic_01 --resume

~/venvs/cboe-collector/bin/python -m cboe_finance_scraper report \
  --output data/collection_v2/diagnostic_01
```

A retomada exige os mesmos código e contrato e conserva a agenda original.
Ela não prorroga o fim da coleta. O comando `report` exige o coletor parado.
Ao encerrar, é feito checkpoint do WAL; backups durante execução precisam
usar o mecanismo de backup do SQLite, não copiar apenas o arquivo principal.

## Piloto de dois pregões

O comando `pilot` **não está liberado com o contrato inicial**. Primeiro é
necessário verificar as pendências indicadas no `preflight`. Não marcar
campos como conhecidos sem evidência nem adaptar critérios ao resultado.

Depois de completar o contrato e verificar o ambiente, cada dia usa um
diretório novo e precisa começar antes da janela pré-abertura, de 15 minutos.
A coleta acompanha a sessão regular e um minuto após seu fechamento.
Feriados, dias curtos e início tardio são recusados para esse piloto.
O comando é:

```bash
~/venvs/cboe-collector/bin/python -m cboe_finance_scraper pilot \
  --date AAAA-MM-DD --output data/collection_v2/pilot_dia_1 \
  --clock-uncertainty-seconds VALOR_VERIFICADO
```

Usar o mesmo contrato/código no segundo dia. A avaliação técnica exige,
separadamente em cada dia: ao menos 99% da grade regular por ativo, 95%
conjunta, respostas íntegras já disponíveis no instante nominal e recebidas
há no máximo dez segundos, p95 de dispersão dos recebimentos até cinco
segundos e todos os slots contabilizados. Um DOM válido precisa ter confirmado
o esquema/identidade do ativo antes daquele ponto. Resposta recebida depois
do ponto nunca conta retroativamente; resposta inválida recente não é
substituída silenciosamente por uma anterior. A cronologia da fonte é
registrada separadamente; esse teste não prova sincronização de eventos.

```bash
~/venvs/cboe-collector/bin/python -m cboe_finance_scraper assess-pilot \
  --runs data/collection_v2/pilot_dia_1 data/collection_v2/pilot_dia_2
```

O avaliador exige datas distintas, mesmo contrato/código e recalcula os
relatórios dos journals. Mesmo dois dias aprovados não liberam treinamento:
ainda faltariam protocolo científico, partições e adaptação dos dados.

## Testes e proveniência

```bash
~/venvs/cboe-collector/bin/python -m unittest discover -s tests -v
```

A integração real de navegador usa apenas um servidor local com dados
inventados. Para incluí-la, definir `CBOE_TEST_BROWSER_BINARY` com o caminho
para Chrome/Chromium instalado. Os demais testes independem do navegador e
da internet. O pacote não importa `.env` nem abre navegador no `--help`.

Referências de implementação:

- [Eventos/timings de Request do Playwright](https://playwright.dev/python/docs/api/class-request#request-timing).
- [Calendários e sessões](https://github.com/gerrymanoim/exchange_calendars).
- [Descrição oficial do Book Viewer](https://www.cboe.com/markets/us/equities/market-statistics/book-viewer).
- [MICs ISO — identificação de BZX/BATS](https://www.iso20022.org/sites/default/files/documents/D7/MIC_Market_Email_Users.pdf).

A evidência do JavaScript e a auditoria que motivou a correção estão nos
registros 075–078 do projeto `rl-stock`. Dados de mercado, logs e journals
não são publicados por este commit.
