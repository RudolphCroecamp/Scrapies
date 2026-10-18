#INITIAL SETUP
  cd scrapies
  py -m venv .venv
  .\.venv\Scripts\Activate.ps1
  python -m pip install --upgrade pip
  python -m pip install -r requirements.txt

#HOW TO USE:
  scrapy crawl checkers -O checkers_products.json
