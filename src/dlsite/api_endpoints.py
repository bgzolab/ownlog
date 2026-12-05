"""Upstream DLsite paths and raw endpoint names.

Raw endpoint names are part of the database contract: the projection parser
replays responses by these exact strings, so renaming one requires a parser
update or a rebuild migration.
"""

import re

BASE_URL = 'https://www.dlsite.com'

FAVORITES_URL = f'{BASE_URL}/home/load/favorite/product'
BOUGHT_URL = f'{BASE_URL}/home/load/bought/product'
PRODUCT_URL = f'{BASE_URL}/home/api/=/product.json'
MYPAGE_URL = f'{BASE_URL}/home/mypage/'

REQUEST_TIMEOUT = 30

COOKIE_DOMAINS = ('www.dlsite.com', 'dlsite.com')

# Product codes are a two-letter site prefix plus a numeric id. The observed
# range includes older 6-digit codes, newer 8-digit ones and VJ codes for the
# voice side, so an RJ-only pattern would silently drop real purchases.
WORKNO_RE = re.compile(r'^[A-Z]{2}\d{5,10}$')

ENDPOINT_FAVORITES = 'dlsite.favorites'
ENDPOINT_BOUGHT = 'dlsite.bought'
ENDPOINT_PRODUCT = 'dlsite.product'
