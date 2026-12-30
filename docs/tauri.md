# Coleta acompanhada na Tauri

Instalação de 30/12/2026 em `~/ailab/cboe-collector/current`, via SSH.
O atalho aponta para a versão identificada pelo SHA-256 do pacote
`296162994ae9b380b6cd9215a81ff727ec33af109accc532f1b4ba57d93ed5b2`.
Ubuntu 24.04, Python 3.12.3 em venv próprio, Playwright 1.57 e Chromium.
Nenhum serviço, alteração de relógio ou coleta automática foi ativado.

## Armazenamento em /data

Manter código, ambiente e logs em `~/ailab/cboe-collector`. Na Tauri,
`/data/home2/ebezerra` pertence a outra conta. Criar apenas o diretório
privado do coletor, sem alterar permissões do diretório pai ou de seus arquivos.
Para configurar uma instalação nova, copiar `deploy/storage.py` e
`deploy/run-session.sh` para `~/ailab/cboe-collector/`. Com o coletor parado,
executar na Tauri o primeiro comando somente se a pasta ainda não existir.

```bash
sudo install -d -m 700 -o ebezerra -g ebezerra /data/home2/ebezerra/cboe-collection
cd ~/ailab/cboe-collector
python3 -B storage.py
```

O configurador cria os diretórios privados `sessions`, `diagnostics`,
`manifests` e `exports` no volume de dados, liga os caminhos antigos a esses
diretórios e verifica SQLite/WAL com arquivos temporários. Recusa migrar
pastas com conteúdo. O lançador `run-session.sh` confere a montagem, usa
a versão instalada e copia cada manifesto concluído para
`manifests/AAAA-MM-DD.json`. O original acompanha o banco. Ambas as
cópias ficam no mesmo disco. Reservar `exports` para futuros derivados.

## Antes da abertura

No terminal da Tauri, conferir o calendário para a data desejada, a hora,
o armazenamento e a sincronização. A data da sessão é a de Nova York.

```bash
cd ~/ailab/cboe-collector/current
day=2026-12-31
.venv/bin/python -m cboe_finance_scraper preflight --date "$day"
./clock-reader
df -h "$HOME" /data
readlink -e ~/ailab/cboe-collector/sessions
```

Em 30/12 havia cerca de 314 GiB disponíveis em `/data` e 19 GiB em `/home`.
O modo supervisionado exige 7 GiB livres ao iniciar, incluindo reserva de
5 GiB. A cada 30 s verifica espaço, sincronização e desvio entre UTC e o
relógio monotônico. Solicita parada se atingir o limite inferior, perder
sincronização, falhar a consulta ou exceder 2 s de desvio. As amostras
ficam em `events` no journal. O erro máximo informado pelo kernel é uma
estimativa instantânea. Os campos do relógio da fonte continuam pendentes.

## Iniciar e acompanhar

Os exemplos seguintes **iniciam coleta real**. Usar somente em ensaio
acompanhado. Antes dos dois dias completos, medir a carga em uma janela
curta com os 18 ativos, por exemplo durante um pregão anterior.

```bash
umask 077
.venv/bin/python -Bu -m cboe_finance_scraper collect \
  --duration-seconds 180 --interval-seconds 5 \
  --output "$HOME/ailab/cboe-collector/diagnostics/$(date -u +%Y%m%dT%H%M%SZ)"
```

Para o dia completo, lançar pelo menos 20 minutos antes da abertura.
Em 31/12/2026 e 04/01/2027 o calendário XNYS instalado indica abertura às
11h30 de São Paulo. O lançamento recomendado é às 11h10, para grade de
11h15 até 18h01 (fim exclusivo). Recalcular em outras datas. O modo
`session` recusa feriados, sessões curtas e primeiro início tardio.
A Tauri tem tmux e `Linger=no`. Manter acompanhamento e conferir o progresso.

```bash
cd ~/ailab/cboe-collector
tmux new-session -d -s "cboe-$day" "bash run-session.sh $day >> logs/$day.log 2>&1"
tail -f "logs/$day.log"
```

Usar `tmux attach -t "cboe-$day"` e Ctrl+C para interromper o coletor.
Encerrar apenas o `tail` não interrompe a coleta. Investigar ausência de
progresso, avisos de respostas ausentes, bloqueios e falhas de parsing.
Não contornar recusas. Após interrupção recuperável, na mesma versão e
antes do fim, usar `bash ~/ailab/cboe-collector/run-session.sh "$day" --resume`. A grade é fixa.
Lacunas permanecem no denominador. Um encerramento incompleto conserva
o SQLite e eventuais WAL/SHM. Não copiar isoladamente o banco ativo.

## Conferir o fechamento

```bash
cd ~/ailab/cboe-collector/current
base="$HOME/ailab/cboe-collector/sessions"
.venv/bin/python -m cboe_finance_scraper verify --output "$base/$day"
cat "$base/$day/report.json"
.venv/bin/python -m cboe_finance_scraper inventory \
  --output "$base" --first 2026-12-31 --last 2027-01-04
```

`verify` compara os hashes do SQLite e do relatório com o manifesto. Depois
de copiar uma pasta fechada para outro volume, repetir no destino e comparar
também o hash do manifesto com a origem. Os logs externos ficam fora do selo.
`inventory` conta datas de sessão do intervalo inclusive, indica ausências,
parciais, inválidas e seladas. Consultar após o fechamento, pois datas futuras
também aparecem como ausentes. Dias curtos são identificados separadamente.

`operational_checks_passed` combina cobertura, contabilização, reconciliação
de pedidos e amostras de saúde. O selo preserva também dias de cobertura
insuficiente. Uma aprovação operacional não atesta a idade do livro. Revisar
os dois dias, as falhas, o relógio e a restauração antes de automatizar.
Ainda faltam monitor independente, recuperação automática de páginas,
backup externo recorrente, agendamento diário e adaptador experimental.

## Implantação e verificações

Na máquina de origem, `bash deploy/tauri.sh` empacota explicitamente os
arquivos de coleta e testes, usa o alias SSH tauri e, se disponível, o
socket autenticado `~/.ssh/tauri-cboe.sock`. Instala em diretório novo por
hash, sem substituir `current`. A primeira instalação já está disponível.
Não trocar de versão durante um pregão ou entre os dois dias do ensaio.

Na Tauri passaram 42 testes, incluindo Chromium com servidor local.
Os comandos abaixo repetem os ensaios sintéticos a partir de `current`.

```bash
PYTHONPATH=tests .venv/bin/python -B - < ../../checks/deploy/check_pages.py
PYTHONPATH=tests .venv/bin/python -B - < ../../checks/deploy/check_day.py
```

- Com 18 páginas simuladas no Chromium e conexão SQLite mantida aberta,
  foram preservadas 90 capturas em cinco rodadas. A primeira levou 4,89 s
  e as quatro seguintes entre 2,10 s e 2,29 s. As páginas geraram apenas
  uma resposta por ativo. A cadência real ainda precisa ser medida.
- O teste de fechamento inseriu lotes sintéticos de 87.696 tentativas e
  43.848 respostas. Relatório, auditoria e selo levaram 7,72 s. A cópia
  temporária foi verificada no mesmo volume. O teste não simula a duração
  de um pregão, a rede externa ou perda do disco.
