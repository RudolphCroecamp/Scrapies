# ScrApies — Grocery Product Scraper

A Python web-scraping project built with **Scrapy** to collect grocery and household product data from South African retailers, including Checkers, Pick n Pay, Takealot, and Woolworths.

The project supports scraping products from multiple retailers, normalizing their different data formats into a common JSONL structure, and importing the normalized products into PostgreSQL for querying through a .NET API.

## Table of Contents

- [Prerequisites](#prerequisites)
- [Project Setup](#project-setup)
- [Discover Available Spiders](#discover-available-spiders)
- [Run the Spiders](#run-the-spiders)
- [Normalize the Scraped Data](#normalize-the-scraped-data)
- [Import Products into PostgreSQL](#import-products-into-postgresql)
- [Run the .NET API and PostgreSQL with Docker](#run-the-net-api-and-postgresql-with-docker)
- [Complete Workflow](#complete-workflow)
- [Project Structure](#project-structure)
- [Troubleshooting](#troubleshooting)
- [Notes](#notes)

---

## Prerequisites

Install the following software before setting up the project:

- **Python:** [Download Python](https://www.python.org/downloads/)
- **Git:** [Download Git](https://git-scm.com/downloads/) — optional if the project is already on your computer.
- **Docker Desktop:** [Download Docker Desktop](https://www.docker.com/products/docker-desktop/) — required for running PostgreSQL and the .NET API through Docker Compose.
- **.NET SDK:** [Download .NET](https://dotnet.microsoft.com/download) — needed if you intend to build or run the API outside Docker.

The commands below use Windows PowerShell.

## Project Setup

### 1. Open the project directory

If you have already downloaded or cloned the repository, navigate to its root directory:

```powershell
cd "C:\Coding Projects\Scrapies\scrapies"
```

Replace the path with the actual location of your project.

If you are cloning the repository for the first time:

```powershell
git clone <your-repository-url>
cd scrapies
```

### 2. Create a Python virtual environment

```powershell
py -m venv .venv
```

A virtual environment isolates the project's Python dependencies from other Python projects on your computer.

### 3. Activate the virtual environment

```powershell
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation because of its execution policy, you can temporarily allow activation for the current PowerShell session:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

### 4. Upgrade pip

```powershell
python -m pip install --upgrade pip
```

### 5. Install the project dependencies

```powershell
python -m pip install -r requirements.txt
```

If the project uses additional dependencies for PostgreSQL importing, install the PostgreSQL adapter as well:

```powershell
python -m pip install psycopg2-binary
```

If `normalize_products.py` or `import_to_postgres.py` has additional dependencies, make sure they are also included in `requirements.txt`.

### 6. Verify the Scrapy installation

```powershell
scrapy version
```

If Scrapy is installed correctly, the command displays its installed version.

---

## Discover Available Spiders

Before running a spider, check which spiders are registered in the project:

```powershell
scrapy list
```

The project is expected to include spiders for these retailers:

- `checkers`
- `picknpay`
- `takealot`
- `woolworths`

Use the exact names returned by `scrapy list` in the commands below. If your spider names differ, replace the example names accordingly.

---

## Run the Spiders

Make sure your virtual environment is active and your terminal is in the project root directory before running any spider.

### 1. Checkers

Run the Checkers spider and export the products to JSON:

```powershell
scrapy crawl checkers -O checkers_items.json
```

The output file is `checkers_items.json`.

### 2. Pick n Pay

Run the Pick n Pay spider:

```powershell
scrapy crawl picknpay -O picknpay_items.json
```

The output file is `picknpay_items.json`.

### 3. Takealot

Run the Takealot spider:

```powershell
scrapy crawl takealot -O takealot_groceries.jsonl
```

The output file is `takealot_groceries.jsonl`.

This example uses JSON Lines format, where each line contains one JSON product record.

### 4. Woolworths

Run the Woolworths spider:

```powershell
scrapy crawl woolworths -O woolworths_all_categories.json
```

The output file is `woolworths_all_categories.json`.

### Understanding `-O` and `-o`

Scrapy supports two common export options:

- `-O filename.json` — overwrites an existing output file.
- `-o filename.json` — appends to an existing output file where the selected feed format supports appending.

For a fresh scrape, use `-O` to avoid mixing results from previous runs with the new dataset.

### Check the exported files

After the spiders finish, verify that the expected output files exist:

```powershell
Get-ChildItem *_items.json, *_groceries.jsonl, *_categories.json
```

You can inspect the size of each file:

```powershell
Get-ChildItem *_items.json, *_groceries.jsonl, *_categories.json |
    Select-Object Name, Length
```

A successful spider run should produce the expected output file, provided the spider retrieves and exports product records successfully.

---

## Normalize the Scraped Data

Each retailer returns product data in a different format. The normalization script converts these different formats into a common schema so products can be compared across retailers.

### 1. Prepare the output directory

Create a directory for normalized data:

```powershell
New-Item -ItemType Directory -Force -Path .\normalized
```

### 2. Run the normalization pipeline

Run the following command from the project root:

```powershell
python normalize_products.py checkers_items.json picknpay_items.json takealot_groceries.jsonl woolworths_items.json shoprite_items.json --output ./normalized/products.jsonl --skip-invalid
```

This command:

- Reads the four scraped datasets.
- Normalizes the retailer-specific product fields.
- Writes the combined output to `normalized/products.jsonl`.
- Uses JSON Lines format for efficient processing of large datasets.
- Skips invalid records when supported by the script's validation logic.

The normalized dataset should contain common fields such as product name, brand, price, currency, sale status, availability, product identifiers, images, retailer information, and the original source data, according to the normalization script's schema.

### 3. Verify the normalized output

Check that the output file exists:

```powershell
Get-Item .\normalized\products.jsonl |
    Select-Object Name, Length
```

Count the normalized product records:

```powershell
(Get-Content .\normalized\products.jsonl | Measure-Object -Line).Lines
```

Each non-empty JSONL line should represent one normalized product record.

Keep the original retailer datasets available so that normalization or import problems can be investigated without scraping everything again.

---

## Import Products into PostgreSQL

The normalized JSONL dataset can be imported into PostgreSQL using `import_to_postgres.py`.

### 1. Install the PostgreSQL Python adapter

With the virtual environment activated, run:

```powershell
python -m pip install psycopg2-binary
```

This package allows Python scripts to connect to PostgreSQL.

### 2. Start PostgreSQL

If PostgreSQL is managed by your Docker Compose configuration, start the required database service before running the importer.

From the directory containing your `compose.yaml` or `docker-compose.yml` file, run:

```powershell
docker compose up -d postgres
```

This assumes the PostgreSQL service is named `postgres` in your Compose configuration.

If your database service has a different name, use the name defined in your Compose file.

Verify that the container is running:

```powershell
docker compose ps
```

### 3. Import the normalized products

Run the importer with your database connection details:

```powershell
python import_to_postgres.py --input normalized/products.jsonl --host localhost --dbname scrapies --user postgres --password yourpassword
```

Replace `yourpassword` with the actual password for your PostgreSQL user.

The command specifies:

| Argument | Purpose |
|---|---|
| `--input` | Path to the normalized JSONL file |
| `--host` | PostgreSQL hostname; use `localhost` when connecting through a published host port |
| `--dbname` | PostgreSQL database name |
| `--user` | PostgreSQL username |
| `--password` | PostgreSQL password |

**Important:** The database `scrapies` must exist, the PostgreSQL user must have the required permissions, and the importer must create or target the appropriate tables. Confirm the implementation of `import_to_postgres.py` for its exact table creation, duplicate handling, and update behaviour.

For a local PostgreSQL installation, make sure the server is running and listening on the expected port, usually `5432`.

### 4. Keep database credentials secure

Avoid committing database passwords to Git or putting them in source code.

For local development, use environment variables or a local `.env` file excluded from version control. If the importer supports environment variables, use those instead of passing the password directly in the command line.

---

## Run the .NET API and PostgreSQL with Docker

The project can use Docker Compose to build and run the .NET API alongside PostgreSQL.

Open a terminal in the directory containing the Compose file.

### 1. Build the API image and start the services

```powershell
docker compose up -d --build
```

This command builds the relevant Docker images and starts the services defined in your Compose configuration in detached mode.

### 2. Check the running containers

```powershell
docker compose ps
```

Confirm that PostgreSQL and the API are running.

### 3. View real-time logs

```powershell
docker compose logs -f
```

To view logs for a particular service, use:

```powershell
docker compose logs -f postgres
```

Replace `postgres` with the relevant service name to inspect another container.

Press `Ctrl+C` to stop following the logs. This does not stop the containers.

### 4. Stop the Docker Compose environment

```powershell
docker compose down
```

This stops and removes the Compose containers and network. Named volumes are normally retained, so database data can persist between restarts.

**Warning:** Avoid `docker compose down -v` unless you deliberately want to remove the Compose-managed volumes and potentially delete your persisted database data.

### 5. Connect the importer and API to the same database

If the importer runs directly on Windows and PostgreSQL runs inside Docker, it should connect through the host port published in the Compose configuration, for example `localhost:5432`.

If the importer runs inside a Compose container, it should normally connect using the PostgreSQL service name, such as `postgres`, rather than `localhost`.

The API and importer must use the same database and compatible table schema if they are expected to access the same products.

---

## Complete Workflow

Use this sequence to scrape fresh products, normalize them, and import them into PostgreSQL.

### Step 1 — Activate the Python environment

```powershell
.\.venv\Scripts\Activate.ps1
```

### Step 2 — Run all four spiders

```powershell
scrapy crawl checkers -O checkers_items.json
scrapy crawl picknpay -O picknpay_items.json
scrapy crawl takealot -O takealot_groceries.jsonl
scrapy crawl woolworths -O woolworths_all_categories.json
```

### Step 3 — Normalize the scraped data

```powershell
New-Item -ItemType Directory -Force -Path .\normalized

python normalize_products.py checkers_items.json picknpay_items.json takealot_groceries.jsonl woolworths_all_categories.json --output ./normalized/products.jsonl --skip-invalid
```

### Step 4 — Start PostgreSQL and the API

```powershell
docker compose up -d --build
```

### Step 5 — Import the products

```powershell
python -m pip install psycopg2-binary

python import_to_postgres.py --input normalized/products.jsonl --host localhost --dbname scrapies --user postgres --password yourpassword
```

Replace `yourpassword` with your real PostgreSQL password and confirm that the published PostgreSQL port, database name, username, and schema match your configuration.

### Step 6 — Monitor the services

```powershell
docker compose ps
docker compose logs -f
```

After the import completes, verify the product count using the relevant PostgreSQL table and test the API endpoints that read product data.

---

## Project Structure

The following is a representative project layout. Some directories and filenames may differ in your actual repository.

```text
scrapies/
├── .venv/
├── groceries/
│   └── spiders/
│       ├── checkers.py
│       ├── picknpay.py
│       ├── takealot.py
│       └── woolworths.py
├── normalized/
│   └── products.jsonl
├── checkers_items.json
├── picknpay_items.json
├── takealot_groceries.jsonl
├── woolworths_all_categories.json
├── normalize_products.py
├── import_to_postgres.py
├── requirements.txt
├── scrapy.cfg
├── compose.yaml
└── README.md
```

The spider names, source files, and Compose filename shown above should match the actual files in your repository.

---

## Troubleshooting

### Scrapy cannot find a spider

Run:

```powershell
scrapy list
```

Use the exact spider name displayed by Scrapy. Make sure your terminal is in the project root and `scrapy.cfg` is present.

### Python cannot find a dependency

Confirm that the virtual environment is activated, then run:

```powershell
python -m pip install -r requirements.txt
```

For the PostgreSQL adapter:

```powershell
python -m pip install psycopg2-binary
```

### PostgreSQL connection refused

Check the database container:

```powershell
docker compose ps
docker compose logs postgres
```

Confirm that PostgreSQL is running and that the expected port is published to the Windows host.

### PostgreSQL authentication failed

Check the username, password, database name, and connection settings. If PostgreSQL was initialized previously with a persisted volume, changing `POSTGRES_PASSWORD` in an environment file alone does not automatically change the existing database user's password.

### Normalization fails

Confirm that all four input files exist and contain valid JSON or JSONL. Use the exact filenames produced by your spiders. Inspect invalid records and normalization errors rather than silently treating every skipped record as a successful import.

### The importer cannot find the database or table

Check that the database exists, the database user has the required permissions, and the importer's expected schema matches the actual PostgreSQL schema.

---

## Notes and Best Practices

- Activate the virtual environment before running Python or Scrapy commands.
- Keep `requirements.txt` updated when dependencies change.
- Do not commit `.venv/`, generated datasets, database credentials, or other sensitive configuration files to version control.
- Add generated output files and local secrets to `.gitignore` where appropriate.
- Keep original scraped files for debugging and reproducibility.
- Treat product IDs as retailer-specific identifiers. Do not assume two retailers' IDs identify the same physical product.
- Preserve prices as numeric values and use a consistent currency, such as `ZAR`, for cross-retailer price comparisons.
- Ensure missing values remain unknown rather than incorrectly treating missing stock, price, or sale information as a definite value.
- For weekly refreshes, establish whether the importer replaces the previous dataset, updates existing records, or inserts new ones before running repeated imports.
- Scraping results can vary due to website changes, rate limits, bot protection, and product availability. A successful spider exit does not necessarily mean every product was collected.

