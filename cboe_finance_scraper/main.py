import datetime
import os

from dotenv import load_dotenv
from pytz import timezone

from cboe_finance_scraper.collect import crawler
from cboe_finance_scraper.config import DATA_FOLDER, URL_dictionary, URLs
from cboe_finance_scraper.helpers.save_data import save_to_df, save_to_mysql
from cboe_finance_scraper.helpers.validation_time import is_valid_time

tz = timezone('US/Eastern')
load_dotenv()
db_user = os.getenv('DB_USER')
db_password = os.getenv('DB_PASSWORD')


cboe_crawler = crawler.CBOECrawler(urls=URLs, urls_dictionary=URL_dictionary)

if __name__ == '__main__':
    while True:
        print(f'Horário requisição: {datetime.datetime.today().time()}')
        print(f'Horário fuso dos dados: {datetime.datetime.now(tz).strftime("%H:%M:%S")}')
        if is_valid_time():
            cboe_crawler.get_html()
        else:
            print('Horário inválido')
            break
    
    # save_to_df()
    # save_to_mysql(db_user, db_password, 'market_quotes')


