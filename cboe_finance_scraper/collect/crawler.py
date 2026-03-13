import csv
import datetime
import os
import time

import numpy as np
import pandas as pd
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from selenium import webdriver
from selenium.webdriver.chrome.service import Service

from cboe_finance_scraper.config import DATA_FOLDER
from cboe_finance_scraper.helpers.save_data import save_to_mysql

load_dotenv()

DB_USER = os.getenv('DATABASE_USER')
DB_PASSWORD = os.getenv('DATABASE_PASSWORD')


class CBOECrawler:

    """
    Classe responsável por realizar a coleta (web scraping) de dados de cotações
    do site da CBOE (Chicago Board Options Exchange).

    A classe utiliza Selenium para acessar páginas web dinamicamente,
    BeautifulSoup para realizar o parsing do HTML e pandas para
    estruturar e armazenar os dados coletados.

    O fluxo geral de funcionamento é:

    1. Inicialização da classe com uma lista de URLs que serão consultadas.
    2. Criação de um driver headless do Chrome usando Selenium.
    3. Acesso às páginas fornecidas nas URLs.
    4. Extração das tabelas de dados de mercado presentes no HTML.
    5. Transformação dos dados em um formato estruturado.
    6. Armazenamento dos dados em arquivos CSV e Parquet.
    7. Persistência em banco de dados MySQL.

    Attributes
    ----------
    urls : list[str]
        Lista de URLs da CBOE que serão acessadas para coleta de dados.

    urls_dictionary : dict
        Dicionário que mapeia cada URL para o nome da empresa ou
        identificador correspondente utilizado na estruturação
        do dataset final.
    """

    def __init__(self, urls, urls_dictionary):
        
        """
        Inicializa a classe CBOECrawler.

        Parameters
        ----------
        urls : list[str]
            Lista contendo as URLs que serão acessadas para realizar
            o scraping dos dados de mercado.

        urls_dictionary : dict
            Dicionário que associa cada URL a um identificador de empresa
            ou ativo financeiro. Esse identificador será utilizado para
            preencher a coluna `Company` no dataset final.

        Notes
        -----
        Esse dicionário é utilizado durante a extração para identificar
        a origem dos dados coletados em cada página.
        """
        
        self.urls = urls
        self.urls_dictionary = urls_dictionary
        

    def load_scrapper(self):
        """
        Cria e configura um driver do navegador Google Chrome utilizando Selenium.

        O navegador é iniciado no modo **headless**, ou seja, sem interface gráfica,
        o que permite executar o processo de scraping em servidores ou pipelines
        automatizados sem necessidade de ambiente gráfico.

        Returns
        -------
        selenium.webdriver.Chrome
            Instância configurada do driver do Chrome pronta para navegação
            e coleta de dados das páginas web.

        Notes
        -----
        O driver é utilizado posteriormente para carregar as páginas da CBOE
        e capturar o HTML completo após o carregamento do conteúdo dinâmico.
        """     
        service = Service()
        options = webdriver.ChromeOptions()
        options.add_argument('--headless')
        driver = webdriver.Chrome(service=service, options=options)
        return driver

    def get_html(self):
        """
        Realiza o scraping das páginas da CBOE e armazena os dados coletados.

        Este método executa o processo completo de coleta e armazenamento
        das informações presentes nas tabelas das páginas fornecidas.

        O processo consiste em:

        1. Criar um driver Selenium.
        2. Acessar cada URL fornecida.
        3. Extrair a tabela HTML contendo os dados de mercado.
        4. Interpretar os valores da tabela (números, horários, etc.).
        5. Estruturar os dados em um DataFrame.
        6. Salvar temporariamente em CSV.
        7. Consolidar os dados em um arquivo Parquet diário.

        Workflow
        --------
        - Tenta carregar um arquivo Parquet já existente para o dia atual.
        - Caso não exista, cria um DataFrame vazio.
        - Para cada URL:
            - Carrega a página.
            - Extrai os dados da tabela com BeautifulSoup.
            - Converte valores numéricos e horários.
            - Armazena temporariamente em CSV.
            - Converte para DataFrame pandas.
            - Adiciona o tipo de transação (asks ou bids).
        - Concatena os novos dados ao DataFrame final.
        - Ajusta tipos de dados numéricos.
        - Reordena as colunas.
        - Salva o resultado em formato Parquet.

        Raises
        ------
        Exception
            Caso ocorra algum erro durante o scraping ou processamento,
            o erro é capturado e exibido no console.

        Notes
        -----
        Estrutura esperada das colunas no dataset final:

        - File_Date : timestamp da coleta do dado
        - Company : empresa ou ativo correspondente à URL
        - Date : data da coleta
        - Time : horário da cotação
        - Shares_Top_of_Book : quantidade de ações no topo do livro
        - Prices_Top_of_Book : preço no topo do livro
        - Price_of_One_Share : preço unitário da ação
        - Number_of_Shares_Sold : volume negociado
        - Transaction_type : tipo da transação (asks ou bids)

        Output
        ------
        Arquivos gerados:

        CSV temporário:
            DATA_FOLDER/raw/data.csv

        Dataset consolidado:
            DATA_FOLDER/raw/data_scrapping_DD_MM_YYYY.parquet

        Também é possível salvar os dados diretamente em um banco MySQL
        através da função `save_to_mysql`.
        """      
        current_date = datetime.date.today()
        driver = self.load_scrapper() 

        try:
            df_final = pd.read_parquet(f'{DATA_FOLDER}/raw/data_scrapping_{current_date.day}_{current_date.month}_{current_date.year}.parquet')
        except:
            df_final = pd.DataFrame()

        try:
            for url in self.urls:
                driver.get(url)
                time.sleep(2)
                site = BeautifulSoup(driver.page_source, 'html.parser')

                table = site.find('table', {'class' : 'bats-table book-viewer-data-table'})

                data = []

                for row in table.find_all('tr'):

                    data_dict = {}

                    for column in row.findAll('td'):
                        data_dict[self.urls_dictionary[url]] = self.urls_dictionary[url]
                        valor = column.text

                        if valor in [None, '', 'NULL', '\xa0', ' ']:
                            data_dict[f'null_{column}'] = None
                        else:
                            try:
                                numero = float(valor.replace(',', ''))
                                data_dict[f'{numero}_{column}'] = numero

                            except Exception as e:
                                pass
                            
                            try: 
                                tempo = datetime.datetime.strptime(valor, '%H:%M:%S').time()
                                data_dict[tempo] = tempo

                            except Exception as e:
                                pass

                    format_date = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    data_dict[format_date] = format_date
                    date = datetime.datetime.today()
                    data_dict[date.date()] = date.date()

                    if data_dict != {}:
                        data.append(data_dict.values())

                with open(f'{DATA_FOLDER}/raw/data.csv', 'w') as f:
                
                    writer = csv.writer(f)
                    writer.writerow(['Company', 'Shares_Top_of_Book', 'Quotes','Prices_Top_of_Book',
                                    'Time', 'Price_of_One_Share', 'Number_of_Shares_Sold',
                                    'File_Date', 'Date'])
                    writer.writerows(data)

                df = pd.read_csv(f'{DATA_FOLDER}/raw/data.csv')
                df['Transaction_type'] = np.array(['drop', 'drop', 'asks', 'asks', 'asks', 'asks', 'asks', 'bids', 'bids', 'bids', 'bids', 'bids'])
                df = df[2:]


                df_final = pd.concat([df_final, df])

            df_final[['Shares_Top_of_Book', 
                      'Prices_Top_of_Book', 
                      'Price_of_One_Share', 
                      'Number_of_Shares_Sold']] = df_final[['Shares_Top_of_Book', 
                                                            'Prices_Top_of_Book', 
                                                            'Price_of_One_Share', 
                                                            'Number_of_Shares_Sold']].astype(float)

            df_final = df_final[['File_Date', 'Company', 'Date', 'Time',
                                'Shares_Top_of_Book', 'Prices_Top_of_Book', 
                                'Price_of_One_Share', 'Number_of_Shares_Sold',
                                'Transaction_type']]

            df_final.to_parquet(f'{DATA_FOLDER}/raw/data_scrapping_{current_date.day}_{current_date.month}_{current_date.year}.parquet', index=False)

            save_to_mysql(df_final, db_user=DB_USER, db_password=DB_PASSWORD)
        except Exception as e:
            print(e)
            print('Erro na página')

        driver.close()
