from pathlib import Path

PROJECTS_FOLDER = Path(__file__).resolve().parents[1]

DATA_FOLDER = PROJECTS_FOLDER / "data"

URLs = ['https://www.cboe.com/us/equities/market_statistics/book/AAPL', # tecnologia, hardware
        'https://www.cboe.com/us/equities/market_statistics/book/TSLA', # automóveis
        'https://www.cboe.com/us/equities/market_statistics/book/CSCO', # equipamentos de comunicação
        'https://www.cboe.com/us/equities/market_statistics/book/MSFT', # sistemas de software
        # 'https://www.cboe.com/us/equities/market_statistics/book/GE', # 
        'https://www.cboe.com/us/equities/market_statistics/book/F', # automóveis
        'https://www.cboe.com/us/equities/market_statistics/book/C', # bancos diversos
        'https://www.cboe.com/us/equities/market_statistics/book/FCX', # cobre
        'https://www.cboe.com/us/equities/market_statistics/book/BAC', # bancos diversos
        'https://www.cboe.com/us/equities/market_statistics/book/KO', # bebidas
        'https://www.cboe.com/us/equities/market_statistics/book/INTC', # semicondutores
        'https://www.cboe.com/us/equities/market_statistics/book/GM', # automóveis
        'https://www.cboe.com/us/equities/market_statistics/book/AAL', # linhas aéreas
        'https://www.cboe.com/us/equities/market_statistics/book/NCLH', # hoteis
        'https://www.cboe.com/us/equities/market_statistics/book/JPM', # bancos diversos
        'https://www.cboe.com/us/equities/market_statistics/book/PFE', # farmaceutica
        'https://www.cboe.com/us/equities/market_statistics/book/MS', # banco de investimento
        'https://www.cboe.com/us/equities/market_statistics/book/DAL', # linhas aéreas
        'https://www.cboe.com/us/equities/market_statistics/book/NEM', # ouro
        'https://www.cboe.com/us/equities/market_statistics/book/GOOG/', # midia interativa e serviços
        'https://www.cboe.com/us/equities/market_statistics/book/META/', # midia interativa e serviços
        'https://www.cboe.com/us/equities/market_statistics/book/NVDA/', # semicondutores
        'https://www.cboe.com/us/equities/market_statistics/book/AMD/', # semicondutores
        'https://www.cboe.com/us/equities/market_statistics/book/DELL/', # tecnologia, hardware
        'https://www.cboe.com/us/equities/market_statistics/book/PEP/', # bebidas
        'https://www.cboe.com/us/equities/market_statistics/book/KDP/', # bebidas
        'https://www.cboe.com/us/equities/market_statistics/book/ABNB/', # hoteis
        'https://www.cboe.com/us/equities/market_statistics/book/BKNG/', # hoteis
        'https://www.cboe.com/us/equities/market_statistics/book/UAL/', # linhas aéreas
        'https://www.cboe.com/us/equities/market_statistics/book/BMY/', # farmaceutica 
        'https://www.cboe.com/us/equities/market_statistics/book/JNJ/', # farmaceutica
        ]

URL_dictionary = {'https://www.cboe.com/us/equities/market_statistics/book/AAPL': 'APPLE INC COM',
        'https://www.cboe.com/us/equities/market_statistics/book/TSLA': 'TESLA INC COM',
        'https://www.cboe.com/us/equities/market_statistics/book/CSCO': 'CISCO SYS INC COM',
        'https://www.cboe.com/us/equities/market_statistics/book/MSFT': 'MICROSOFT CORP COM',
        # 'https://www.cboe.com/us/equities/market_statistics/book/GE': 'GENERAL ELECTRIC CO COM NEW',
        'https://www.cboe.com/us/equities/market_statistics/book/F': 'FORD MTR CO DEL COM',
        'https://www.cboe.com/us/equities/market_statistics/book/C': 'CITIGROUP INC COM NEW',
        'https://www.cboe.com/us/equities/market_statistics/book/FCX': 'FREEPORT-MCMORAN INC CL B',
        'https://www.cboe.com/us/equities/market_statistics/book/BAC': 'BK OF AMERICA CORP COM',
        'https://www.cboe.com/us/equities/market_statistics/book/KO': 'COCA COLA CO COM',
        'https://www.cboe.com/us/equities/market_statistics/book/INTC': 'INTEL CORP COM',
        'https://www.cboe.com/us/equities/market_statistics/book/GM': 'GENERAL MTRS CO COM',
        'https://www.cboe.com/us/equities/market_statistics/book/AAL': 'AMERICAN AIRLS GROUP INC COM',
        'https://www.cboe.com/us/equities/market_statistics/book/NCLH': 'NORWEGIAN CRUISE LINE HLDG LTD SHS',
        'https://www.cboe.com/us/equities/market_statistics/book/JPM': 'JPMORGAN CHASE & CO COM',
        'https://www.cboe.com/us/equities/market_statistics/book/PFE': 'PFIZER INC COM',
        'https://www.cboe.com/us/equities/market_statistics/book/MS': 'MORGAN STANLEY COM NEW',
        'https://www.cboe.com/us/equities/market_statistics/book/DAL': 'DELTA AIR LINES INC DEL COM NEW',
        'https://www.cboe.com/us/equities/market_statistics/book/NEM': 'NEWMONT CORP COM',
        'https://www.cboe.com/us/equities/market_statistics/book/GOOG/': 'ALPHABET INC CAP STK CL C',
        'https://www.cboe.com/us/equities/market_statistics/book/META/': 'META PLATFORMS INC CL A',
        'https://www.cboe.com/us/equities/market_statistics/book/NVDA/': 'NVIDIA CORPORATION COM',
        'https://www.cboe.com/us/equities/market_statistics/book/AMD/': 'ADVANCED MICRO DEVICES INC COM',  
        'https://www.cboe.com/us/equities/market_statistics/book/DELL/': 'DELL TECHNOLOGIES INC CL C',  
        'https://www.cboe.com/us/equities/market_statistics/book/PEP/': 'PEPSICO INC COM',
        'https://www.cboe.com/us/equities/market_statistics/book/KDP/': 'KEURIG DR PEPPER INC COM',
        'https://www.cboe.com/us/equities/market_statistics/book/ABNB/': 'AIRBNB INC COM CL A',
        'https://www.cboe.com/us/equities/market_statistics/book/BKNG/': 'BOOKING HOLDINGS INC COM',
        'https://www.cboe.com/us/equities/market_statistics/book/UAL/': 'UNITED AIRLS HLDGS INC COM',
        'https://www.cboe.com/us/equities/market_statistics/book/BMY/': 'BRISTOL-MYERS SQUIBB CO COM',
        'https://www.cboe.com/us/equities/market_statistics/book/JNJ/': 'JOHNSON & JOHNSON COM'
        }




