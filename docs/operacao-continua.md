# Do ensaio acompanhado à coleta contínua da Cboe

Plano de 30/12/2026 para `fix/reliable-collection-v2`, base `fa012ff`.
Escopo restrito à aquisição, preservação e entrega de observações BZX
(MIC BATS). Referências locais em `../rl-stock/docs`, registros 075–089.
O indicador principal é o número de **datas de pregão distintas com cobertura
demonstrada**, sempre acompanhado do total de sessões previstas no calendário.

O [guia da Tauri](tauri.md) registra a implantação e as etapas já testadas.
O piloto acompanhado ainda precisa medir o desempenho em pregão.

## O que foi verificado

- Em 30/12, no Mac, um ambiente temporário novo com Python 3.11 e
  `requirements-collector.txt` passou no `pip check`, nos 33 testes unitários
  e na integração com Chrome e servidor sintético. A integração levou
  115 s no total. Medir o tempo de partida no host definitivo antes de
  definir a antecedência do disparo. Não houve nova consulta à Cboe.
- O v2 já separa tentativas, capturas DOM, respostas e eventos em SQLite/WAL.
  A exclusão de escritor vale por diretório. A retomada exige o mesmo código
  e contrato. Dois diretórios diferentes ainda podem coletar a mesma sessão.
- Em `collection/cli.py`, `collect` começa agora e dura o intervalo solicitado.
  Não alinha o início à sessão. Só `pilot` fixa a janela completa. O
  `preflight` de 30/12 indica cinco pendências do marcador (significado,
  fuso, formato, evidência e regra de data) e a incerteza do relógio local.
  Não preencher esses campos por conveniência.
- Em uma cópia da captura AAPL de 21/12, o relatório reproduziu 271/360
  pontos válidos (75,28%). A conferência do original em leitura imutável
  passou no `integrity_check` e nos hashes de 151 respostas e 358 HTMLs.
  O registro 088 atribui as lacunas a 81 respostas antigas, quatro pontos
  sem resposta e quatro com relógios inconsistentes. O intervalo mediano
  entre disponibilidades foi 11,33 s. O próprio `reload` excedeu 10 s em
  81/151 respostas. Aumentar leituras do DOM não acelera o visualizador.
- Os 1.004 negócios pareados com Alpaca/SIP no registro 087 têm horários
  compatíveis com Nova York naquela janela. Isso não data as ofertas.
  Preservar `Last updated` e o quarto campo dos negócios em bruto. Não
  deslocar horários por três horas nem assumir atraso zero. A comparação
  de profundidade BZX do registro 089 permanece pendente.

## 1. Preparar o host e testar falhas

A máquina escolhida é a Tauri, em substituição à workstation02. Verificar acesso, espaço, sincronização, versão do Chromium,
ambiente persistente separado e testes do README. Não depender de um venv
em `/private/tmp`. O ambiente antigo do Mac já não carregava o calendário.
O Mac tinha 2,9 GiB livres na primeira consulta de 30/12.

O journal AAPL ocupou 3.760.128 bytes em 30 minutos. Escalar linearmente
por 18 ativos e 406 minutos sugere **0,85 GiB por sessão**, cerca de 17 GiB
em 20 sessões antes de WAL, logs, exportação e cópias. Medir o pico real
no ensaio. Proponho exigir espaço para duas sessões mais uma reserva do
sistema antes de iniciar, com cópia verificada em outro volume a cada dia.
Interromper de forma controlada ao atingir a reserva. Nunca apagar brutos
automaticamente para abrir espaço.

Antes de usar a fonte, simular 18 páginas locais, respostas lentas, 403,
queda do navegador, reinício, perda de relógio e falta de espaço. Medir
memória e duração do fechamento com 87.696 tentativas. A retomada já consulta só as chaves de tentativas e o relatório lê as
confirmações incrementalmente. Testar restauração e reprodução do relatório.

## 2. Acompanhar duas sessões completas

Usar o modo diagnóstico `session`, separado de `pilot`. Congelar
antes da abertura datas, revisão, contrato, universo dos 18 ativos na ordem
do TOML, ambiente, limites e destino. Usar dois dias distintos e a mesma
versão. Uma execução curta com os 18 ativos deve preceder esses dias para
verificar carga e acesso normal. Não contornar bloqueios ou alterar o timer.

- Usar XNYS em America/New_York e calcular as fronteiras UTC para cada data.
  Abrir o processo antes da janela de 15 minutos pré-abertura, manter as
  páginas até um minuto após o fechamento e drenar respostas pendentes.
  Na sessão cheia são 4.872 pontos por ativo a cada 5 s, incluindo 4.680
  regulares (84.240 pares ativo/ponto regulares). Feriados ficam fora.
  Classificar dias curtos separadamente e respeitar o fechamento antecipado.
- Registrar sincronização e incerteza antes, a cada minuto e depois.
  Interromper e preservar evidências se perder sincronização ou se a
  divergência entre tempo decorrido UTC e monotônico ultrapassar 2 s,
  conforme 081. Não corrigir timestamps retroativamente.
- Acompanhar progresso a cada 30 s, última resposta por ativo, HTTP, erros
  de esquema, profundidade, divergências DOM/resposta e disco. Alertar se
  faltar progresso ou resposta por 60 s (limite operacional proposto).
  Uma página com falha fica em cache em `ViewerPages.page_for` hoje.
  Para falhas transitórias, propor até duas reaberturas com espera crescente,
  registrando cada tentativa e exigindo nova confirmação de identidade.
  Suspender o ativo em bloqueio explícito. Não disparar consultas extras
  para preencher lacunas.

## 3. Decidir com dois relatórios diários

| Medida | Regra proposta para a decisão |
| --- | --- |
| Continuidade e integridade | Exigir todas as tentativas contabilizadas, nenhum estado pendente sem explicação, pedidos conciliados com respostas ou falhas, hashes e restauração verificados, relógio acompanhado e ausência de perda silenciosa. |
| Cobertura regular | Manter 99% por ativo, 95% conjunta e p95 da dispersão conjunta até 5 s em cada dia. Publicar numeradores, denominadores, maior lacuna por ativo e motivo de cada exclusão. |
| Cronologia e uso científico | Manter os bloqueios de `pilot` e `assess-pilot`. O diagnóstico nunca vale como aprovação. Mesmo com sucesso operacional, `training_ready=false`. |

Para cada ponto regular, selecionar a última resposta com corpo disponível
até o ponto (`responses.observed_utc`), após exigir confirmação DOM já
disponível. Exigir resposta válida, cinco preços distintos por lado e
`response_end_utc <= observed_utc`, com idade desde o fim da resposta entre
0 e 10 s. Uma resposta inválida mais recente impede recorrer à anterior.
Relatar à parte o estado de mercado recebido, inclusive transições na
abertura. Uma releitura não renova recebimento nem capacidade. Preservar
divergências de vínculo DOM/resposta sem usar respostas futuras.

**Promover a coleta observacional somente se ambos os dias passarem em
integridade e cobertura.** Se falhar, separar problemas locais de limites
do frontend. Corrigir problemas locais e repetir o ensaio. Se a cadência
for limitante, comparar uma fonte de profundidade autorizada ou definir
um contrato novo de observações irregulares antes de outra campanha.
Não aprovar retrospectivamente dias com um limite de idade maior.

## 4. Automatizar e entregar

Após aprovação operacional, usar um timer do systemd no Ubuntu para chamar
o planejador diariamente antes da janela, inclusive após reinício. O
planejador consulta o calendário e mantém uma trava por campanha e data,
com diretório `data/collection_v2/<campanha>/<data-NY>/`. Retomar somente
o plano original ainda aberto, com tentativas limitadas e sem refazer slots
passados. Registrar dias parciais e ausentes mesmo que nenhum processo
tenha iniciado, reconciliando o inventário com o calendário. Um monitor
independente deve detectar ausência de início, progresso e fechamento.

Após parar o escritor e consolidar o WAL, conferir SQLite, chaves,
contagens e hashes dos brutos. Selar journal, plano, contrato, versões,
logs, amostras do relógio e relatório com manifesto SHA-256. Conferir a
cópia externa. Reprocessar somente cópias e versionar derivados. Publicar
no inventário uma linha por data com estado, cobertura e hash do manifesto.
Uma retomada nunca acrescenta um pregão. Suspender a automação se falharem
integridade, cobertura ou espaço e revisar antes de continuar.

### Contrato com o pipeline experimental

Manter o SQLite v2 como original. Planejar um adaptador offline para JSONL
comprimido, testado contra `../rl-stock/rl_boleta/data_pipeline.py`,
`validate_snapshot` (schema 1). Não passar pelo adaptador Parquet legado.

- Uma observação por resposta elegível, com `snapshot_id` estável derivado
  da campanha, data e ID da resposta, `ticker`, `source` e proveniência
  até o corpo original. `available_at` em UTC nunca antecede a disponibilidade
  do corpo e das confirmações exigidas. Manter `book_at=null`.
- Exportar `bids` e `asks` com cinco níveis, preços em USD e quantidades em
  ações (`price`, `size`). Os dez negócios são independentes dos lados.
  O consumidor exige `trades[].at` completo. Sem regra fundamentada para
  data e fuso, reter o registro no bruto e reportar a rejeição.
- Testar com dados sintéticos a ordem dos ativos, precisão, duplicatas,
  lacunas e ausência de informação futura. Entregar também a máscara de
  validade por ponto para impedir reutilização de uma resposta anterior a
  uma falha. Validar essa máscara no consumidor antes de liberar o uso.
  Preservar as grades experimentais, partições e arquivos históricos.
