
# ============================================================
#                    BATCH 16 - TASK 5
#          WEB SCRAPING & HTML DATA EXTRACTION
# ============================================================
# Author      : Shiny Alina W
# Date        : 18-12-2026
# Objective   :
#     To develop a configuration-driven Python application
#     using BeautifulSoup to extract specialty drug catalog
#     information from multiple HTML pages, clean and
#     normalize the extracted data, export a CSV backup,
#     and load the records into a PostgreSQL database.
#
# ============================================================
#                    PSEUDOCODE
# ============================================================
#
# STEP 1: Import the required Python libraries.
#
# STEP 2: Load database, scraping, and file path
#         configurations from settings.ini.
#
# STEP 3: Configure logging for console and log file output.
#
# STEP 4: Establish a PostgreSQL database connection.
#
# STEP 5: Execute the SQL initialization script to create
#         the staging table if it does not exist.
#
# STEP 6: Retrieve multiple HTML pages using local file
#         reading or HTTP requests.
#
# STEP 7: Parse HTML documents using BeautifulSoup.
#
# STEP 8: Locate drug-card containers and extract product
#         details using HTML tags and attributes.
#
# STEP 9: Clean currency values and normalize extracted
#         text, casing, and storage conditions.
#
# STEP 10: Handle missing manufacturer information using
#          the default value UNKNOWN.
#
# STEP 11: Store extracted records in a pandas DataFrame
#          and remove duplicate SKU records.
#
# STEP 12: Export normalized records into a CSV file.
#
# STEP 13: Load records into the PostgreSQL staging table
#          using a transaction-based operation.
#
# STEP 14: Log the total pages processed, records loaded,
#          and cold-chain item count.
#
# STEP 15: Log successful completion or execution errors.
#
# ============================================================
#                    IMPORT LIBRARIES
# ============================================================

import re
import logging
import configparser
from pathlib import Path

import requests
import pandas as pd

from bs4 import BeautifulSoup
from sqlalchemy import create_engine, text


# ============================================================
#              PROJECT DIRECTORY & CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent

config = configparser.ConfigParser()

CONFIG_FILE = BASE_DIR / "config" / "settings.ini"

if not CONFIG_FILE.exists():
    raise FileNotFoundError("settings.ini file not found")

config.read(CONFIG_FILE)

# Database configuration
DB_HOST = config.get("database", "host")
DB_PORT = config.get("database", "port")
DB_NAME = config.get("database", "dbname")
DB_USER = config.get("database", "user")
DB_PASSWORD = config.get("database", "password")

# Scraping configuration
BASE_URL = config.get("scraping", "base_url")
USE_LOCAL_FILES = config.getboolean("scraping", "use_local_files")

LOCAL_HTML_DIR = BASE_DIR / config.get(
    "scraping", "local_html_dir"
)

PAGE_FILES = [
    page.strip()
    for page in config.get("scraping", "page_files").split(",")
]

REQUEST_TIMEOUT = config.getint(
    "scraping", "request_timeout_sec"
)

# File path configuration
SQL_FILE = BASE_DIR / config.get("paths", "sql_init_file")
OUTPUT_CSV = BASE_DIR / config.get("paths", "output_csv")
LOG_FILE = BASE_DIR / config.get("paths", "log_file")


# ============================================================
#                    LOGGING CONFIGURATION
# ============================================================

LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler()
    ]
)

logger = logging.getLogger(__name__)


# ============================================================
#                    DATABASE CONNECTION
# ============================================================

def create_database_engine():

    database_url = (
        f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}"
        f"@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    )

    engine = create_engine(database_url)

    logger.info("PostgreSQL engine created successfully")

    return engine


# ============================================================
#                 INITIALIZE DATABASE TABLE
# ============================================================

def initialize_database(engine):

    if not SQL_FILE.exists():
        raise FileNotFoundError(
            f"SQL initialization file not found: {SQL_FILE}"
        )

    with open(SQL_FILE, "r", encoding="utf-8") as file:
        sql_script = file.read()

    with engine.begin() as conn:
        conn.execute(text(sql_script))

    logger.info("Database table initialized successfully")


# ============================================================
#                    FETCH HTML PAGES
# ============================================================

def fetch_html_page(filename):

    if USE_LOCAL_FILES:

        file_path = LOCAL_HTML_DIR / filename

        logger.info("Reading local HTML file: %s", filename)

        if not file_path.exists():
            raise FileNotFoundError(
                f"HTML file not found: {file_path}"
            )

        return file_path.read_text(encoding="utf-8")

    else:

        url = f"{BASE_URL.rstrip('/')}/{filename}"

        try:
            logger.info("Fetching HTML page: %s", url)

            response = requests.get(
                url,
                timeout=REQUEST_TIMEOUT
            )

            response.raise_for_status()

            return response.text

        except requests.RequestException as error:

            logger.error(
                "Failed to fetch %s: %s",
                filename,
                error
            )

            return None


# ============================================================
#              EXTRACT AND NORMALIZE DRUG DATA
# ============================================================

def extract_drug_data(html_content, source_page):

    soup = BeautifulSoup(html_content, "html.parser")

    drug_cards = soup.select("div.drug-card")

    records = []

    for card in drug_cards:

        # Extract SKU
        sku_code = card.get("data-sku", "").strip().upper()

        # Extract drug name
        name_tag = card.find("h2", class_="drug-name")
        drug_name = (
            name_tag.get_text(strip=True) if name_tag else ""
        )

        # Extract therapeutic area
        area_tag = card.find("span", class_="therapeutic-area")
        therapeutic_area = (
            area_tag.get_text(strip=True) if area_tag else ""
        )

        # Extract dosage form
        dosage_tag = card.find("span", class_="dosage-form")
        dosage_form = (
            dosage_tag.get_text(strip=True) if dosage_tag else ""
        )

        # Extract and normalize price
        price_tag = card.find("span", class_="unit-price")

        raw_price = (
            price_tag.get_text(strip=True) if price_tag else ""
        )

        cleaned_price = re.sub(r"[^0-9.]", "", raw_price)

        unit_price_usd = round(float(cleaned_price), 2)

        # Extract storage condition
        storage_tag = card.find("span", class_="storage-tag")

        storage_text = (
            storage_tag.get_text(strip=True)
            if storage_tag else ""
        )

        requires_cold_chain = (
            "cold-chain" in storage_text.lower()
        )

        # Extract stock status
        stock_tag = card.find("span", class_="stock-status")

        stock_status = (
            stock_tag.get_text(strip=True).upper()
            if stock_tag else "UNKNOWN"
        )

        # Extract manufacturer with defensive fallback
        manufacturer_tag = card.find(
            "span",
            class_="manufacturer"
        )

        manufacturer = (
            manufacturer_tag.get_text(strip=True)
            if manufacturer_tag else "UNKNOWN"
        )

        # Store extracted record
        record = {
            "sku_code": sku_code,
            "drug_name": drug_name,
            "therapeutic_area": therapeutic_area,
            "dosage_form": dosage_form,
            "unit_price_usd": unit_price_usd,
            "requires_cold_chain": requires_cold_chain,
            "stock_status": stock_status,
            "manufacturer": manufacturer,
            "source_page": source_page
        }

        records.append(record)

        logger.info(
            "Extracted drug record: %s",
            sku_code
        )

    logger.info(
        "Total drug cards extracted from %s: %d",
        source_page,
        len(records)
    )

    return records


# ============================================================
#                  PROCESS MULTIPLE HTML PAGES
# ============================================================

def scrape_catalog():

    all_records = []

    pages_processed = 0

    for filename in PAGE_FILES:

        html_content = fetch_html_page(filename)

        if html_content is None:
            continue

        page_records = extract_drug_data(
            html_content,
            filename
        )

        all_records.extend(page_records)

        pages_processed += 1

    logger.info(
        "Total HTML pages processed: %d",
        pages_processed
    )

    return all_records, pages_processed


# ============================================================
#                 DATAFRAME & CSV EXPORT
# ============================================================

def export_catalog_to_csv(records):

    df = pd.DataFrame(records)

    if df.empty:
        raise ValueError("No drug records were extracted")

    # Remove duplicate SKU records
    df.drop_duplicates(
        subset=["sku_code"],
        keep="first",
        inplace=True
    )

    # Create output directory
    OUTPUT_CSV.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    # Export CSV backup
    df.to_csv(
        OUTPUT_CSV,
        index=False
    )

    logger.info(
        "CSV backup exported successfully: %s",
        OUTPUT_CSV
    )

    logger.info(
        "Total unique drug records: %d",
        len(df)
    )

    return df


# ============================================================
#                  POSTGRESQL DATA LOADING
# ============================================================

def load_data_to_postgresql(df, engine):

    with engine.begin() as conn:

        # Clear existing records for idempotent loading
        conn.execute(
            text("TRUNCATE TABLE stg_scraped_drug_catalog")
        )

        # Insert normalized records
        df.to_sql(
            "stg_scraped_drug_catalog",
            con=conn,
            if_exists="append",
            index=False
        )

    logger.info(
        "Records loaded into PostgreSQL successfully"
    )


# ============================================================
#                  PROCESSING SUMMARY
# ============================================================

def log_processing_summary(df, pages_processed):

    total_records = len(df)

    cold_chain_count = int(
        df["requires_cold_chain"].sum()
    )

    logger.info("========== PROCESSING SUMMARY ==========")

    logger.info(
        "HTML files parsed: %d",
        pages_processed
    )

    logger.info(
        "Total drug catalog records loaded: %d",
        total_records
    )

    logger.info(
        "Cold-chain items: %d",
        cold_chain_count
    )

    logger.info(
        "Ambient items: %d",
        total_records - cold_chain_count
    )

    logger.info("========================================")


# ============================================================
#                    MAIN EXECUTION
# ============================================================

def main():

    engine = None

    try:

        logger.info("Web scraper application started")

        # Create database connection
        engine = create_database_engine()

        # Initialize database table
        initialize_database(engine)

        # Scrape HTML catalog pages
        records, pages_processed = scrape_catalog()

        if not records:
            raise ValueError("No records extracted from HTML pages")

        # Create DataFrame and export CSV
        df = export_catalog_to_csv(records)

        # Load records into PostgreSQL
        load_data_to_postgresql(df, engine)

        # Log processing summary
        log_processing_summary(
            df,
            pages_processed
        )

        logger.info(
            "WEB SCRAPING APPLICATION COMPLETED SUCCESSFULLY"
        )

    except Exception:

        logger.exception(
            "Web scraping application failed"
        )

        raise

    finally:

        if engine is not None:
            engine.dispose()
            logger.info("Database connection closed")


# ============================================================
#                    PROGRAM ENTRY POINT
# ============================================================

if __name__ == "__main__":

    main()
