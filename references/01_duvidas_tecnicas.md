# Como instalar o chrome para fazer as coletas

## Passo a passo para sua instalação (Linux)
1. baixar o chrome
```bash 
~$ wget https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
```

2. Instalar o chrome
```bash
~$ sudo apt install ./google-chrome-stable_current_amd64.deb
```
 1. Instalar [chromedriver](https://googlechromelabs.github.io/chrome-for-testing/)
```bash
~$ wget https://edgedl.me.gvt1.com/edgedl/chrome/chrome-for-testing/120.0.6099.216/linux64/chromedriver-linux64.zip
```

1. Descompactar o arquivo
```bash
~$ unzip chromedriver-linux64.zip
```

1. Entrar na pasta do chromedriver
```bash
~$ cd chromedriver-linux64
```
1. Mover o arquivo
```bash
~$ sudo mv chromedriver /usr/sbin/
```
# Adicionar arquivo .csv no MySQL
Caso seja necessário adicionar um arquivo `.csv` no MySQL, basta usar o seguinte comando:

```bash
mysqlimport --fields-terminated-by=, --local -u {user} -p {nome do banco} {nome da tabela}.csv
```
Em nosso caso, é: `mysqlimport --fields-terminated-by=, --local -u root -p simstock market_quotes.csv`
