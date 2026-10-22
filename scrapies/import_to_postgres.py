#!/usr/bin/env python3
"""
PostgreSQL Importer for Normalised Products
-------------------------------------------
Reads JSONL normalized product data and performs bulk upserts into PostgreSQL.

Dependencies:
    pip install psycopg2-binary
"""

import json
import os
import sys
import argparse
from typing import List, Dict, Any
import psycopg2
from psycopg2.extras import execute_values

# Batch size for bulk inserts
BATCH_SIZE = 1000

UPSERT_QUERY = """
INSERT INTO products (
    record_id, source, source_item_id, name, brand, description, category,
    price, currency, original_price, on_sale, sale_status_source,
    discount_percentage, in_stock, stock_status, rating, review_count,
    product_url, image_urls, attributes, store_ids, delivery_info,
    raw_data, source_file
) VALUES %s
ON CONFLICT (source, source_item_id) DO UPDATE SET
    record_id = EXCLUDED.record_id,
    name = EXCLUDED.name,
    brand = EXCLUDED.brand,
    description = EXCLUDED.description,
    category = EXCLUDED.category,
    price = EXCLUDED.price,
    currency = EXCLUDED.currency,
    original_price = EXCLUDED.original_price,
    on_sale = EXCLUDED.on_sale,
    sale_status_source = EXCLUDED.sale_status_source,
    discount_percentage = EXCLUDED.discount_percentage,
    in_stock = EXCLUDED.in_stock,
    stock_status = EXCLUDED.stock_status,
    rating = EXCLUDED.rating,
    review_count = EXCLUDED.review_count,
    product_url = EXCLUDED.product_url,
    image_urls = EXCLUDED.image_urls,
    attributes = EXCLUDED.attributes,
    store_ids = EXCLUDED.store_ids,
    delivery_info = EXCLUDED.delivery_info,
    raw_data = EXCLUDED.raw_data,
    source_file = EXCLUDED.source_file,
    updated_at = CURRENT_TIMESTAMP;
"""

def record_to_tuple(rec: Dict[str, Any]) -> tuple:
    """Converts a dictionary record into a tuple aligned with the SQL parameters."""
    return (
        rec.get("record_id"),
        rec.get("source"),
        str(rec.get("source_item_id")),
        rec.get("name"),
        rec.get("brand"),
        rec.get("description"),
        rec.get("category"),
        rec.get("price"),
        rec.get("currency", "ZAR"),
        rec.get("original_price"),
        rec.get("on_sale"),
        rec.get("sale_status_source"),
        rec.get("discount_percentage"),
        rec.get("in_stock"),
        rec.get("stock_status"),
        rec.get("rating"),
        rec.get("review_count"),
        rec.get("product_url"),
        json.dumps(rec.get("image_urls", [])),
        json.dumps(rec.get("attributes", {})),
        json.dumps(rec.get("store_ids", [])),
        json.dumps(rec.get("delivery_info")) if rec.get("delivery_info") is not None else None,
        json.dumps(rec.get("raw_data", {})),
        rec.get("source_file"),
    )

def import_jsonl_to_postgres(jsonl_path: str, db_config: Dict[str, str]) -> None:
    if not os.path.exists(jsonl_path):
        print(f"Error: File '{jsonl_path}' not found.", file=sys.stderr)
        sys.exit(1)

    print(f"Connecting to PostgreSQL ({db_config['host']}:{db_config['port']}/{db_config['dbname']})...")
    conn = psycopg2.connect(**db_config)
    cursor = conn.cursor()

    batch: List[tuple] = []
    total_inserted = 0

    try:
        with open(jsonl_path, "r", encoding="utf-8") as f:
            for line_num, line in enumerate(f, 1):
                line_str = line.strip()
                if not line_str:
                    continue

                rec = json.loads(line_str)
                batch.append(record_to_tuple(rec))

                if len(batch) >= BATCH_SIZE:
                    execute_values(cursor, UPSERT_QUERY, batch)
                    conn.commit()
                    total_inserted += len(batch)
                    print(f"Imported {total_inserted} records...", end="\r")
                    batch.clear()

            # Insert remaining batch
            if batch:
                execute_values(cursor, UPSERT_QUERY, batch)
                conn.commit()
                total_inserted += len(batch)

        print(f"\nSuccessfully imported/updated {total_inserted} total records into PostgreSQL.")

    except Exception as e:
        conn.rollback()
        print(f"\nImport failed: {e}", file=sys.stderr)
        sys.exit(1)
    finally:
        cursor.close()
        conn.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import normalised JSONL product data into PostgreSQL.")
    parser.add_argument("--input", default="normalized/products.jsonl", help="Path to input JSONL file")
    parser.add_argument("--host", default=os.getenv("PGHOST", "localhost"), help="PostgreSQL Host")
    parser.add_argument("--port", default=os.getenv("PGPORT", "5432"), help="PostgreSQL Port")
    parser.add_argument("--dbname", default=os.getenv("PGDATABASE", "scrapies"), help="Database Name")
    parser.add_argument("--user", default=os.getenv("PGUSER", "postgres"), help="Database User")
    parser.add_argument("--password", default=os.getenv("PGPASSWORD", ""), help="Database Password")

    args = parser.parse_args()

    db_config = {
        "host": args.host,
        "port": args.port,
        "dbname": args.dbname,
        "user": args.user,
        "password": args.password,
    }

    import_jsonl_to_postgres(args.input, db_config)