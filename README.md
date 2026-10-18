# Checkers Grocery Scraper

A Python web-scraping project built with **Scrapy** to collect grocery and cleaning product data from Checkers South Africa.

## Prerequisites

Before getting started, make sure you have installed:

- [Python](https://www.python.org/downloads/)
- Git (optional, if cloning the repository)

## Initial Setup

Follow these steps to set up the project on your local machine.

### 1. Navigate to the project directory

```powershell
cd scrapies
```

### 2. Create a virtual environment

```powershell
py -m venv .venv
```

### 3. Activate the virtual environment

```powershell
.\.venv\Scripts\Activate.ps1
```

### 4. Upgrade pip

```powershell
python -m pip install --upgrade pip
```

### 5. Install project dependencies

```powershell
python -m pip install -r requirements.txt
```

## How to Use

Make sure your virtual environment is activated and you are in the project root directory.

### Run the Checkers spider

```powershell
scrapy crawl checkers -O checkers_products.json
```

This command runs the `checkers` spider and exports the scraped product data to `checkers_products.json`. The file will be created if it doesn't exist, or overwritten if it already exists.

### View available spiders

To list all available spiders in the project, run:

```powershell
scrapy list
```

## Project Structure

```text
scrapies/
├── .venv/                         # Python virtual environment
├── groceries/
│   └── spiders/
│       └── checkers.py            # Checkers spider
├── checkers_groceries_cleaning.txt # Starting category URLs
├── requirements.txt               # Python dependencies
├── scrapy.cfg                     # Scrapy project configuration
└── README.md                      # Project documentation
```

## Notes

- Activate the virtual environment before running Scrapy commands.
- Keep `requirements.txt` updated when project dependencies change.
- Do not commit `.venv/` or other generated environment files to version control.
- The exported JSON file contains the scraped product data and can be used for further processing or analysis.
