import datetime
import pandas as pd
from sqlalchemy import create_engine
from pathlib import Path
from cboe_finance_scraper.config import DATA_FOLDER


def save_to_mysql(db_user, db_password, table_name, engine=None):
    """
    Salva os dados coletados do processo de scraping no banco de dados MySQL.

    Esta função realiza a leitura do arquivo Parquet gerado pelo processo
    de coleta de dados (scraping) e insere os registros na tabela
    especificada em um banco de dados MySQL.

    O arquivo carregado corresponde ao dataset gerado no dia atual,
    armazenado na camada **raw** do pipeline de dados.

    Caso uma engine de conexão com o banco não seja fornecida, a função
    cria automaticamente uma conexão utilizando as credenciais fornecidas.

    Parameter
    ----------
    db_user : str
        Nome de usuário utilizado para autenticação no banco de dados MySQL.

    db_password : str
        Senha correspondente ao usuário do banco de dados.

    table_name : str
        Nome da tabela no banco de dados onde os dados serão inseridos.

    engine : sqlalchemy.engine.Engine, optional
        Objeto de conexão (engine) já criado para o banco de dados.
        Caso seja `None`, uma nova engine será criada automaticamente.

    Notes
    -----
    - Os dados são inseridos utilizando o método `append`, ou seja,
      novos registros são adicionados à tabela sem sobrescrever os dados existentes.
    - O método utiliza a função `pandas.DataFrame.to_sql`, que automaticamente
      converte o DataFrame em registros compatíveis com SQL.
    - O banco de dados utilizado é **MySQL** via driver `mysqlconnector`.

    Caminho do arquivo lido:
        DATA_FOLDER/raw/data_scrapping_DD_MM_YYYY.parquet

    Example
    -------
    >>> save_to_mysql(
    ...     db_user="root",
    ...     db_password="1234",
    ...     table_name="market_quotes"
    ... )
    """

    current_date = datetime.date.today()
    df = pd.read_parquet(f'{DATA_FOLDER}/raw/data_scrapping_{current_date.day}_{current_date.month}_{current_date.year}.parquet')
    if engine is None:
        #engine = create_engine(f'mysql+mysqlconnector://{db_user}:{db_password}@localhost/simstock') # máquina local
        engine = create_engine(f'mysql+mysqlconnector://{db_user}:{db_password}@127.0.0.1:3306/simstock') # máquina cefet

    df.to_sql(table_name, engine, if_exists='append', index=False)

def save_to_df():
    """
    Consolida os dados diários no dataset final da camada de pré-processamento.

    Esta função é responsável por atualizar o dataset histórico consolidado,
    combinando os dados coletados no dia atual com os dados já existentes.

    O processo consiste em:

    1. Ler o dataset consolidado existente na camada **preprocessed**.
    2. Ler os dados coletados no dia atual armazenados na camada **raw**.
    3. Concatenar ambos os datasets.
    4. Salvar novamente o dataset consolidado atualizado.

    Esse processo geralmente é executado ao final do dia para garantir
    que os dados coletados durante o scraping sejam incorporados
    ao dataset histórico.

    Notes
    -----
    Estrutura de armazenamento utilizada no pipeline:

    Camada raw:
        Contém dados brutos coletados no scraping diário.

        Exemplo:
        DATA_FOLDER/raw/data_scrapping_DD_MM_YYYY.parquet

    Camada preprocessed:
        Contém o dataset histórico consolidado.

        Exemplo:
        DATA_FOLDER/preprocessed/df_final.parquet

    Returns
    -------
    None
        A função não retorna valores. O resultado é persistido diretamente
        no arquivo Parquet consolidado.

    OBS.: Caso seja a primeira vez rodando o scrapper, o arquivo df_final.parquet 
    será criado.
    """

    current_date = datetime.date.today()

    df_final_path = Path(DATA_FOLDER) / "preprocessed" / "df_final.parquet"
    df2_path = Path(DATA_FOLDER) / "raw" / f"data_scrapping_{current_date.day}_{current_date.month}_{current_date.year}.parquet"
    
    df2 = pd.read_parquet(df2_path)
    
    if df_final_path.exists():
        df1 = pd.read_parquet(df_final_path)
        df_final = pd.concat([df1, df2], ignore_index=True)
    else:
        df_final = df2
    
    df_final.to_parquet(df_final_path, index=False)



