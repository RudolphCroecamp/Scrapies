#!/usr/bin/env python3
"""
Product Data Normalisation Pipeline
----------------------------------
Reads raw product JSON/JSONL files from South African retailers (Takealot, Woolworths,
Checkers, Pick n Pay), normalises product fields into a unified schema, performs strict
validation, and streams the output to a JSONL file ready for PostgreSQL ingestion.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from typing import Any, Dict, Generator, List, Optional, Set, Tuple


# ==============================================================================
# 1. CONSTANTS & SCHEMAS
# ==============================================================================

CANONICAL_SOURCES = {
    "takealot",
    "woolworths",
    "checkers",
    "shoprite",
    "picknpay",
}

SOURCE_FILENAME_MAP = {
    "takealot": "takealot",
    "woolworths": "woolworths",
    "checkers": "checkers",
    "shoprite": "shoprite",
    "pnp": "picknpay",
    "picknpay": "picknpay",
    "pick_n_pay": "picknpay",
}


# ==============================================================================
# 2. HELPER FUNCTIONS & CLEANERS
# ==============================================================================

def clean_string(val: Any) -> Optional[str]:
    """Trims whitespace and converts empty strings/nulls to None."""
    if val is None:
        return None
    s = str(val).strip()
    return s if s else None


def parse_float(val: Any) -> Optional[float]:
    """Safely converts input to float; returns None on failure or NaN/Inf."""
    if val is None or val == "":
        return None
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return None
        return f
    except (ValueError, TypeError):
        return None


def parse_int(val: Any) -> Optional[int]:
    """Safely converts input to int; returns None on failure."""
    if val is None or val == "":
        return None
    try:
        # Handle string floats like "10.0"
        return int(float(val))
    except (ValueError, TypeError):
        return None


def parse_bool(val: Any) -> Optional[bool]:
    """Safely converts truthy/falsy inputs to bool or None."""
    if val is None:
        return None
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        s = val.strip().lower()
        if s in ("true", "1", "yes", "y", "in_stock", "instock", "available"):
            return True
        if s in ("false", "0", "no", "n", "out_of_stock", "outofstock", "unavailable"):
            return False
    return None


def clean_url(val: Any) -> Optional[str]:
    """Validates basic URL format."""
    s = clean_string(val)
    if s and (s.startswith("http://") or s.startswith("https://") or s.startswith("//")):
        return s
    return None



def parse_unit_and_pack_info(title: str, price: float):
    """
    Parses unit quantity, unit type, pack count, and calculates normalized price.
    Examples:
    - "Nescafé Gold 200g" -> (200.0, 'g', 1, price_per_100g)
    - "Long Life Milk 6x1L" -> (6000.0, 'ml', 6, price_per_100ml)
    - "Eggs 18 Pack" -> (18.0, 'unit', 18, price_per_item)
    """
    if not title or price <= 0:
        return None, None, 1, None

    title_lower = title.lower()

    # 1. Check for Multipack patterns (e.g. "6x1l", "4 x 250g", "pack of 6")
    pack_count = 1
    pack_match = re.search(r'(\d+)\s*x\s*(\d+(?:\.\d+)?)\s*(kg|g|l|ml)', title_lower)
    
    if pack_match:
        count = int(pack_match.group(1))
        single_qty = float(pack_match.group(2))
        u_type = pack_match.group(3)
        pack_count = count
        
        # Convert total weight/volume
        total_qty = count * single_qty
        if u_type == 'kg':
            total_qty *= 1000
            u_type = 'g'
        elif u_type == 'l':
            total_qty *= 1000
            u_type = 'ml'

        price_per_base = (price / total_qty) * 100 # Price per 100g or 100ml
        return total_qty, u_type, pack_count, round(price_per_base, 4)

    # 2. Check for Single Unit Weight/Volume (e.g. "200g", "1.5L", "500 ml")
    size_match = re.search(r'(\d+(?:\.\d+)?)\s*(kg|g|l|ml)', title_lower)
    if size_match:
        qty = float(size_match.group(1))
        u_type = size_match.group(2)

        # Standardize units: kg -> g, l -> ml
        if u_type == 'kg':
            qty *= 1000
            u_type = 'g'
        elif u_type == 'l':
            qty *= 1000
            u_type = 'ml'

        # Base price calculated per 100g or per 100ml
        price_per_base = (price / qty) * 100
        return qty, u_type, 1, round(price_per_base, 4)

    # 3. Check for Pack of Items (e.g. "18 pack", "6 pack eggs")
    count_match = re.search(r'(\d+)\s*(pack|pk|piece|pc)', title_lower)
    if count_match:
        count = int(count_match.group(1))
        price_per_item = price / count
        return count, 'unit', count, round(price_per_item, 4)

    return None, None, 1, None



def format_takealot_image_url(url: str) -> str:
    """Replaces Takealot's raw {size} placeholder with 'xlpreview'."""
    if not url:
        return url
    return url.replace("{size}", "xlpreview")

# ==============================================================================
# 3. RETAILER-SPECIFIC MAPPERS
# ==============================================================================

def map_takealot(raw: Dict[str, Any]) -> Dict[str, Any]:
    # Source ID
    item_id = clean_string(raw.get("product_id")) or clean_string(raw.get("tsin"))
    
    # Prices
    price = parse_float(raw.get("price"))
    orig_price = parse_float(raw.get("original_price"))
    
    # Category
    category = None
    cats = raw.get("categories") or raw.get("category")
    if isinstance(cats, list) and cats:
        category = " > ".join([str(c) for c in cats if c])
    elif isinstance(cats, str):
        category = cats

    # Images
    images = []
    imgs = raw.get("image_urls") or raw.get("images")
    if isinstance(imgs, list):
        images = [format_takealot_image_url(clean_url(img)) for img in imgs if clean_url(img)]
    elif isinstance(imgs, str) and clean_url(imgs):
        images = [format_takealot_image_url(clean_url(imgs))]

    # Store IDs (Distribution Centres)
    store_ids = []
    dcs = raw.get("distribution_centres")
    if isinstance(dcs, list):
        store_ids = [str(dc) for dc in dcs if dc is not None]

    # Delivery info
    delivery_info = {}
    if "estimated_delivery" in raw:
        delivery_info["estimated_delivery"] = raw["estimated_delivery"]

    # Attributes & Metadata
    attributes = {
        "tsin": raw.get("tsin"),
        "badges": raw.get("badges"),
        "rating_distribution": raw.get("rating_distribution"),
        "is_imported": raw.get("is_imported"),
        "add_to_cart_available": raw.get("add_to_cart_available"),
        "product_listing_id": raw.get("product_listing_id"),
    }

    return {
        "source_item_id": item_id,
        "name": clean_string(raw.get("title")),
        "brand": clean_string(raw.get("brand")),
        "description": clean_string(raw.get("subtitle")) or clean_string(raw.get("description")),
        "category": category,
        "price": price,
        "currency": clean_string(raw.get("currency")) or "ZAR",
        "original_price": orig_price,
        "sale_status_source": parse_bool(raw.get("on_sale")),
        "in_stock": parse_bool(raw.get("in_stock")),
        "stock_status": clean_string(raw.get("stock_status")),
        "rating": parse_float(raw.get("rating")),
        "review_count": parse_int(raw.get("review_count")),
        "product_url": clean_url(raw.get("product_url")),
        "image_urls": images,
        "attributes": {k: v for k, v in attributes.items() if v is not None},
        "store_ids": store_ids,
        "delivery_info": delivery_info if delivery_info else None,
    }


def map_woolworths(raw: Dict[str, Any]) -> Dict[str, Any]:
    item_id = clean_string(raw.get("product_id")) or clean_string(raw.get("requested_product_id"))
    
    # Categories
    category = None
    cats = raw.get("categories")
    if isinstance(cats, list) and cats:
        category = " > ".join([str(c) for c in cats if c])
    elif isinstance(cats, str):
        category = cats

    # Images
    images = []
    img = clean_url(raw.get("image_url"))
    if img:
        images.append(img)

    # Price lists
    price_lists = raw.get("price_lists") or []
    
    return {
        "source_item_id": item_id,
        "name": clean_string(raw.get("name")),
        "brand": clean_string(raw.get("brand")),
        "description": clean_string(raw.get("description")),
        "category": category,
        "price": parse_float(raw.get("price")),
        "currency": clean_string(raw.get("currency")) or "ZAR",
        "original_price": parse_float(raw.get("original_price")),
        "sale_status_source": parse_bool(raw.get("on_sale")),
        "in_stock": parse_bool(raw.get("in_stock")),
        "stock_status": clean_string(raw.get("stock_status")),
        "rating": parse_float(raw.get("rating")),
        "review_count": parse_int(raw.get("review_count")),
        "product_url": clean_url(raw.get("product_url")),
        "image_urls": images,
        "attributes": {
            "price_lists": price_lists,
            "discovered_in_categories": raw.get("discovered_in_categories"),
        },
        "store_ids": [],
        "delivery_info": None,
    }


def map_checkers(raw: Dict[str, Any]) -> Dict[str, Any]:
    item_id = clean_string(raw.get("product_id")) or clean_string(raw.get("barcode"))
    
    # Checkers price evaluation
    price = parse_float(raw.get("price"))
    if price is None:
        price = parse_float(raw.get("discounted_price"))

    raw_old = parse_float(raw.get("old_price"))
    orig_price = None

    if raw_old is not None and price is not None:
        # Checkers Cents vs Rands Anomaly Guard
        # If old_price is heavily scaled up (e.g. 4299 vs 42.99)
        if raw_old > price * 10 and abs((raw_old / 100.0) - price) < 1.0:
            orig_price = round(raw_old / 100.0, 2)
        elif raw_old > price:
            orig_price = raw_old
        elif raw_old == price:
            orig_price = raw_old
    elif raw_old is not None:
        orig_price = raw_old

    # Attributes conversion
    attr_dict = {}
    raw_attrs = raw.get("attributes")
    if isinstance(raw_attrs, list):
        for entry in raw_attrs:
            if isinstance(entry, dict) and "name" in entry and "value" in entry:
                k = str(entry["name"]).strip()
                v = entry["value"]
                if k in attr_dict:
                    if not isinstance(attr_dict[k], list):
                        attr_dict[k] = [attr_dict[k]]
                    attr_dict[k].append(v)
                else:
                    attr_dict[k] = v
    elif isinstance(raw_attrs, dict):
        attr_dict = raw_attrs

    # Extract barcode metadata
    if raw.get("barcode"):
        attr_dict["barcode"] = raw.get("barcode")
    if raw.get("article_number"):
        attr_dict["article_number"] = raw.get("article_number")

    # Images
    images = []
    for field in ["image_url", "product_card_image_url"]:
        u = clean_url(raw.get(field))
        if u and u not in images:
            images.append(u)

    # URL Check: Exclude category/department URLs
    product_url = None
    candidate_url = clean_url(raw.get("product_url"))
    source_url = clean_url(raw.get("source_url"))
    
    if candidate_url and "/p/" in candidate_url:
        product_url = candidate_url
    elif source_url and "/p/" in source_url:
        product_url = source_url

    # Delivery & Fulfilment
    delivery_info = {}
    if "service_option" in raw:
        delivery_info["service_option"] = raw["service_option"]
    if "fulfilment_pattern" in raw:
        delivery_info["fulfilment_pattern"] = raw["fulfilment_pattern"]

    return {
        "source_item_id": item_id,
        "name": clean_string(raw.get("name")) or clean_string(raw.get("display_name")),
        "brand": clean_string(raw.get("brand")),
        "description": clean_string(raw.get("description")),
        "category": clean_string(raw.get("department")),
        "price": price,
        "currency": clean_string(raw.get("currency")) or "ZAR",
        "original_price": orig_price,
        "sale_status_source": parse_bool(raw.get("is_on_promotion")),
        "in_stock": parse_bool(raw.get("in_stock")),
        "stock_status": clean_string(raw.get("stock_status")),
        "rating": parse_float(raw.get("rating")),
        "review_count": parse_int(raw.get("review_count")),
        "product_url": product_url,
        "image_urls": images,
        "attributes": attr_dict,
        "store_ids": [],
        "delivery_info": delivery_info if delivery_info else None,
    }


def map_shoprite(raw: Dict[str, Any]) -> Dict[str, Any]:
    item_id = clean_string(raw.get("product_id")) or clean_string(raw.get("barcode"))
    
    # Checkers price evaluation
    price = parse_float(raw.get("price"))
    if price is None:
        price = parse_float(raw.get("discounted_price"))

    raw_old = parse_float(raw.get("old_price"))
    orig_price = None

    if raw_old is not None and price is not None:
        # Checkers Cents vs Rands Anomaly Guard
        # If old_price is heavily scaled up (e.g. 4299 vs 42.99)
        if raw_old > price * 10 and abs((raw_old / 100.0) - price) < 1.0:
            orig_price = round(raw_old / 100.0, 2)
        elif raw_old > price:
            orig_price = raw_old
        elif raw_old == price:
            orig_price = raw_old
    elif raw_old is not None:
        orig_price = raw_old

    # Attributes conversion
    attr_dict = {}
    raw_attrs = raw.get("attributes")
    if isinstance(raw_attrs, list):
        for entry in raw_attrs:
            if isinstance(entry, dict) and "name" in entry and "value" in entry:
                k = str(entry["name"]).strip()
                v = entry["value"]
                if k in attr_dict:
                    if not isinstance(attr_dict[k], list):
                        attr_dict[k] = [attr_dict[k]]
                    attr_dict[k].append(v)
                else:
                    attr_dict[k] = v
    elif isinstance(raw_attrs, dict):
        attr_dict = raw_attrs

    # Extract barcode metadata
    if raw.get("barcode"):
        attr_dict["barcode"] = raw.get("barcode")
    if raw.get("article_number"):
        attr_dict["article_number"] = raw.get("article_number")

    # Images
    images = []
    for field in ["image_url", "product_card_image_url"]:
        u = clean_url(raw.get(field))
        if u and u not in images:
            images.append(u)

    # URL Check: Exclude category/department URLs
    product_url = None
    candidate_url = clean_url(raw.get("product_url"))
    source_url = clean_url(raw.get("source_url"))
    
    if candidate_url and "/p/" in candidate_url:
        product_url = candidate_url
    elif source_url and "/p/" in source_url:
        product_url = source_url

    # Delivery & Fulfilment
    delivery_info = {}
    if "service_option" in raw:
        delivery_info["service_option"] = raw["service_option"]
    if "fulfilment_pattern" in raw:
        delivery_info["fulfilment_pattern"] = raw["fulfilment_pattern"]

    return {
        "source_item_id": item_id,
        "name": clean_string(raw.get("name")) or clean_string(raw.get("display_name")),
        "brand": clean_string(raw.get("brand")),
        "description": clean_string(raw.get("description")),
        "category": clean_string(raw.get("department")),
        "price": price,
        "currency": clean_string(raw.get("currency")) or "ZAR",
        "original_price": orig_price,
        "sale_status_source": parse_bool(raw.get("is_on_promotion")),
        "in_stock": parse_bool(raw.get("in_stock")),
        "stock_status": clean_string(raw.get("stock_status")),
        "rating": parse_float(raw.get("rating")),
        "review_count": parse_int(raw.get("review_count")),
        "product_url": product_url,
        "image_urls": images,
        "attributes": attr_dict,
        "store_ids": [],
        "delivery_info": delivery_info if delivery_info else None,
    }


def map_picknpay(raw: Dict[str, Any]) -> Dict[str, Any]:
    item_id = clean_string(raw.get("product_code"))
    
    # Old Price: Treat 0 or negative as invalid
    orig_price = parse_float(raw.get("old_price"))
    if orig_price is not None and orig_price <= 0:
        orig_price = None

    # Categories
    category = None
    cats = raw.get("categories")
    if isinstance(cats, list) and cats:
        category = " > ".join([str(c) for c in cats if c])
    elif isinstance(cats, str):
        category = cats

    # Images
    images = []
    imgs = raw.get("images")
    if isinstance(imgs, list):
        for img in imgs:
            u = clean_url(img.get("url") if isinstance(img, dict) else img)
            if u and u not in images:
                images.append(u)

    # In stock / availability
    in_stock = parse_bool(raw.get("in_stock"))
    if in_stock is None:
        in_stock = parse_bool(raw.get("available"))

    return {
        "source_item_id": item_id,
        "name": clean_string(raw.get("name")),
        "brand": clean_string(raw.get("brand")),
        "description": clean_string(raw.get("description")),
        "category": category,
        "price": parse_float(raw.get("price")),
        "currency": clean_string(raw.get("currency")) or "ZAR",
        "original_price": orig_price,
        "sale_status_source": parse_bool(raw.get("on_sale")),
        "in_stock": in_stock,
        "stock_status": clean_string(raw.get("stock_status")),
        "rating": parse_float(raw.get("average_rating")),
        "review_count": parse_int(raw.get("number_of_reviews")),
        "product_url": clean_url(raw.get("product_url")),
        "image_urls": images,
        "attributes": {},
        "store_ids": [],
        "delivery_info": None,
    }


# ==============================================================================
# 4. CORE NORMALISATION ENGINE
# ==============================================================================

class Normaliser:
    """Normalises raw retailer objects into unified, validated schemas."""

    MAPPERS = {
        "takealot": map_takealot,
        "woolworths": map_woolworths,
        "checkers": map_checkers,
        "shoprite": map_shoprite,
        "picknpay": map_picknpay,
    }

    @classmethod
    def normalise(
        cls,
        raw_obj: Dict[str, Any],
        source: str,
        source_file: str
    ) -> Tuple[Optional[Dict[str, Any]], List[str]]:
        """
        Normalises a single product record.
        Returns (normalised_dict, validation_errors).
        """
        errors = []
        source = source.lower()
        if source not in cls.MAPPERS:
            return None, [f"Unsupported source retailer: '{source}'"]

        mapper = cls.MAPPERS[source]
        mapped = mapper(raw_obj)

        source_item_id = mapped.get("source_item_id")
        if not source_item_id:
            errors.append("Missing required field: source_item_id")

        name = mapped.get("name")
        if not name:
            errors.append("Missing required field: product name")

        price = mapped.get("price")
        if price is None or price <= 0:
            errors.append(f"Invalid or missing price: {price}")

        # Price Reconciliation & Discount Logic
        orig_price = mapped.get("original_price")
        if orig_price is not None and orig_price <= 0:
            orig_price = None

        on_sale = mapped.get("sale_status_source")
        discount_pct = None

        if orig_price is not None and price is not None and orig_price > price:
            on_sale = True
            discount_pct = round(((orig_price - price) / orig_price) * 100.0, 2)
        elif orig_price is not None and price is not None and orig_price <= price:
            if on_sale is not True:
                on_sale = False
            orig_price = None  # Discount not valid

        # Ratings & Reviews Validation
        rating = mapped.get("rating")
        if rating is not None and not (0 <= rating <= 5):
            errors.append(f"Rating out of bounds (0-5): {rating}")
            rating = None

        review_count = mapped.get("review_count")
        if review_count is not None and review_count < 0:
            errors.append(f"Negative review count: {review_count}")
            review_count = None

        if errors:
            return None, errors

        # Construct final validated schema
        record_id = f"{source}-{source_item_id}"
        
        normalised = {
            "record_id": record_id,
            "source": source,
            "source_item_id": str(source_item_id),
            "name": name,
            "brand": mapped.get("brand"),
            "description": mapped.get("description"),
            "category": mapped.get("category"),
            "price": float(price),
            "currency": mapped.get("currency") or "ZAR",
            "original_price": float(orig_price) if orig_price is not None else None,
            "on_sale": on_sale,
            "sale_status_source": mapped.get("sale_status_source"),
            "discount_percentage": discount_pct,
            "in_stock": mapped.get("in_stock"),
            "stock_status": mapped.get("stock_status"),
            "rating": float(rating) if rating is not None else None,
            "review_count": int(review_count) if review_count is not None else None,
            "product_url": mapped.get("product_url"),
            "image_urls": mapped.get("image_urls") or [],
            "attributes": mapped.get("attributes") or {},
            "store_ids": mapped.get("store_ids") or [],
            "delivery_info": mapped.get("delivery_info"),
            "raw_data": raw_obj,
            "source_file": source_file,
        }

        return normalised, []


# ==============================================================================
# 5. STREAMING FILE READERS & SOURCE DETECTORS
# ==============================================================================

def detect_source_from_filename(filename: str) -> Optional[str]:
    """Infers the canonical source from filename or path."""
    clean_name = os.path.basename(filename).lower()
    for key, canonical in SOURCE_FILENAME_MAP.items():
        if key in clean_name:
            return canonical
    return None


def stream_json_or_jsonl(filepath: str) -> Generator[Tuple[int, Dict[str, Any]], None, None]:
    """
    Streams records from JSON/JSONL files handling UTF-8 and UTF-8 BOM.
    Yields tuples of (record_line_number, record_dict).
    """
    with open(filepath, "r", encoding="utf-8-sig") as f:
        # Peak first non-whitespace character
        pos = f.tell()
        first_char = ""
        while True:
            ch = f.read(1)
            if not ch or not ch.isspace():
                first_char = ch
                break
        f.seek(pos)

        if first_char in ("[", "{"):
            # Attempt parsing complete JSON object or array
            try:
                data = json.load(f)
                if isinstance(data, list):
                    for idx, item in enumerate(data, 1):
                        if isinstance(item, dict):
                            yield idx, item
                elif isinstance(data, dict):
                    if "products" in data and isinstance(data["products"], list):
                        for idx, item in enumerate(data["products"], 1):
                            if isinstance(item, dict):
                                yield idx, item
                    elif "items" in data and isinstance(data["items"], list):
                        for idx, item in enumerate(data["items"], 1):
                            if isinstance(item, dict):
                                yield idx, item
                    else:
                        yield 1, data
            except json.JSONDecodeError:
                # Fallback to line-by-line streaming if standard JSON parsing fails
                f.seek(pos)
                for line_num, line in enumerate(f, 1):
                    line_str = line.strip()
                    if line_str:
                        yield line_num, json.loads(line_str)
        else:
            # JSONL Line-by-line reading
            for line_num, line in enumerate(f, 1):
                line_str = line.strip()
                if line_str:
                    try:
                        yield line_num, json.loads(line_str)
                    except json.JSONDecodeError as e:
                        raise ValueError(f"Line {line_num}: Invalid JSON syntax ({e})")


def gather_input_files(paths: List[str]) -> List[str]:
    """Recursively locates .json and .jsonl files."""
    files = []
    for path in paths:
        if os.path.isfile(path):
            if path.endswith((".json", ".jsonl")):
                files.append(path)
        elif os.path.isdir(path):
            for root, _, filenames in os.walk(path):
                for fn in sorted(filenames):
                    if fn.endswith((".json", ".jsonl")):
                        files.append(os.path.join(root, fn))
    return sorted(files)


# ==============================================================================
# 6. PIPELINE RUNNER & CLI INTERFACE
# ==============================================================================

class PipelineStats:
    def __init__(self):
        self.files_processed = 0
        self.records_read = 0
        self.records_written = 0
        self.records_skipped = 0
        self.duplicates_found = 0
        self.source_counts = {s: 0 for s in CANONICAL_SOURCES}
        self.missing_fields_count = 0
        self.unknown_price_or_stock = 0
        self.on_sale_count = 0

    def print_summary(self):
        print("\n==========================================")
        print("    NORMALISATION PIPELINE SUMMARY")
        print("==========================================")
        print(f"Files Processed:           {self.files_processed}")
        print(f"Total Records Read:        {self.records_read}")
        print(f"Total Records Written:     {self.records_written}")
        print(f"Records Skipped:           {self.records_skipped}")
        print(f"Duplicate IDs Encountered: {self.duplicates_found}")
        print("------------------------------------------")
        print("Records per Retailer:")
        for src, count in self.source_counts.items():
            print(f"  - {src:12s}: {count}")
        print("------------------------------------------")
        print(f"Records on Sale:           {self.on_sale_count}")
        print(f"Unknown Price/Stock:       {self.unknown_price_or_stock}")
        print("==========================================\n")


def run_pipeline(
    input_paths: List[str],
    output_path: str,
    explicit_source: Optional[str] = None,
    skip_invalid: bool = False
) -> PipelineStats:
    stats = PipelineStats()
    seen_record_ids: Set[str] = set()

    files = gather_input_files(input_paths)
    if not files:
        print("Warning: No valid .json or .jsonl files found in input.", file=sys.stderr)
        return stats

    # Ensure output directory exists
    out_dir = os.path.dirname(output_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as out_f:
        for file_path in files:
            stats.files_processed += 1
            source = explicit_source or detect_source_from_filename(file_path)

            if not source:
                err_msg = f"Error: Cannot determine source for file '{file_path}'. Specify --source."
                if skip_invalid:
                    print(err_msg, file=sys.stderr)
                    continue
                else:
                    raise ValueError(err_msg)

            try:
                for line_num, raw_record in stream_json_or_jsonl(file_path):
                    stats.records_read += 1
                    
                    norm_record, errors = Normaliser.normalise(raw_record, source, file_path)

                    if errors:
                        stats.records_skipped += 1
                        msg = f"[{file_path} Line {line_num}] Invalid record skipped: {', '.join(errors)}"
                        if skip_invalid:
                            print(msg, file=sys.stderr)
                            continue
                        else:
                            raise ValueError(msg)

                    record_id = norm_record["record_id"]

                    # Duplicate record_id handling
                    if record_id in seen_record_ids:
                        stats.duplicates_found += 1
                        stats.records_skipped += 1
                        msg = f"[{file_path} Line {line_num}] Duplicate record_id '{record_id}' encountered. Skipping duplicate."
                        print(msg, file=sys.stderr)
                        continue

                    seen_record_ids.add(record_id)

                    # Update statistics
                    stats.records_written += 1
                    stats.source_counts[norm_record["source"]] += 1
                    if norm_record["on_sale"]:
                        stats.on_sale_count += 1
                    if norm_record["price"] is None or norm_record["in_stock"] is None:
                        stats.unknown_price_or_stock += 1

                    # Stream JSONL write
                    out_f.write(json.dumps(norm_record, ensure_ascii=False) + "\n")

            except Exception as e:
                if skip_invalid:
                    print(f"Error processing file '{file_path}': {e}", file=sys.stderr)
                    continue
                else:
                    raise

    return stats






def main():
    parser = argparse.ArgumentParser(
        description="Normalise web-scraped product data from South African retailers for PostgreSQL ingestion."
    )
    parser.add_argument(
        "inputs",
        nargs="*",
        help="Input files or directories containing JSON/JSONL scraped files."
    )
    parser.add_argument(
        "--input-dir",
        help="Input directory containing JSON/JSONL scraped files."
    )
    parser.add_argument(
        "-o", "--output",
        required=True,
        help="Destination JSONL output file path."
    )
    parser.add_argument(
        "-s", "--source",
        choices=list(CANONICAL_SOURCES),
        help="Explicitly override source retailer for inputs (takealot, woolworths, checkers, shoprite, picknpay)."
    )
    parser.add_argument(
        "--skip-invalid",
        action="store_true",
        help="Skip invalid records and print warnings to stderr instead of stopping execution."
    )

    args = parser.parse_args()

    input_targets = []
    if args.inputs:
        input_targets.extend(args.inputs)
    if args.input_dir:
        input_targets.append(args.input_dir)

    if not input_targets:
        parser.error("No input files or directories provided. Use positional inputs or --input-dir.")

    stats = run_pipeline(
        input_paths=input_targets,
        output_path=args.output,
        explicit_source=args.source,
        skip_invalid=args.skip_invalid
    )
    
    stats.print_summary()


if __name__ == "__main__":
    main()