"""Retired unsafe API; historical implementation remains in Git d2a09cc."""


class CBOECrawler:
    def __init__(self, urls, urls_dictionary):
        self.urls, self.urls_dictionary = urls, urls_dictionary

    def get_html(self):
        raise RuntimeError('Legacy daily-file writer retired. Use python -m cboe_finance_scraper collect --output NEW_DIRECTORY')
