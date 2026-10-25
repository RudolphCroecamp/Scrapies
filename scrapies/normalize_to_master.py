import json
import os
import re
import uuid
import psycopg2
from psycopg2.extras import execute_values
from datetime import datetime, timezone
from unidecode import unidecode

# Database Connection
DB_CONFIG = {
    "dbname": "scrapies",
    "user": "postgres",
    "password": "wZnU4tMI8N979b_aMPZ7r1wEh4BaNuhXkWyozA0OwVo",
    "host": "localhost",
    "port": "5432"
}

# Load KNOWN_BRANDS from brands.txt if present, otherwise fall back to a core list
KNOWN_BRANDS = set()
if os.path.exists("brands.txt"):
    with open("brands.txt", "r", encoding="utf-8") as f:
        KNOWN_BRANDS = {unidecode(line.strip().lower()) for line in f if line.strip()}
else:
    KNOWN_BRANDS = {
        "nescafe", "jacobs", "douwe egberts", "ricoffy", "frisco", "moccona",
        "sasko", "golden cloud", "snowflake", "white star", "ace", "iwisa",
        "selati", "huletts", "clover", "parmalat", "fairmont", "first choice",
        "sunfoil", "excella", "d'lite", "knorr", "robertsons", "rajah",
        "checkers", "housebrand", "pnp", "no name", "woolworths", "takealot",
        "shoprite", "sixty60"
    }


# Non-descriptive noise words to ignore in key generation
STOP_WORDS = {
    "jar", "pouch", "refill", "tin", "can", "bottle", "fresh", "premium", 
    "super", "value", "choice", "brand", "housebrand", "no name", "special", 
    "promo", "pack", "pk", "box", "tub", "sachet", "tray",
    "flavoured", "flavored", "flavour", "flavor", "flav", "sports", "drink", "kids", "concentrate", "soft"  # <-- Beverage filler
}


def extract_unit_info(title):
    title_lower = title.lower()

    pack_match = re.search(r'(\d+)\s*x\s*(\d+(?:\.\d+)?)\s*(kg|g|l|ml)', title_lower)
    if pack_match:
        count = int(pack_match.group(1))
        single_qty = float(pack_match.group(2))
        u_type = pack_match.group(3)
        total_qty = count * single_qty

        if u_type == 'kg':
            total_qty *= 1000; u_type = 'g'
        elif u_type == 'l':
            total_qty *= 1000; u_type = 'ml'
            
        return total_qty, u_type, count

    single_match = re.search(r'(\d+(?:\.\d+)?)\s*(kg|g|l|ml)', title_lower)
    if single_match:
        qty = float(single_match.group(1))
        u_type = single_match.group(2)
        
        if u_type == 'kg':
            qty *= 1000; u_type = 'g'
        elif u_type == 'l':
            qty *= 1000; u_type = 'ml'
            
        return qty, u_type, 1

    return None, None, 1


def normalize_unit_spacing(text):
    """
    Closes the gap between numbers and unit metrics.
    Examples:
      '500 ML' -> '500ML'
      '2.5 kg' -> '2.5KG'
      '750 ml' -> '750ML'
    """
    if not text:
        return ""
    # Remove space between number and unit
    return re.sub(r'(\d+(?:\.\d+)?)\s+(kg|g|l|ml)\b', r'\1\2', text, flags=re.IGNORECASE)

def format_unit_display(qty, u_type):
    """
    Formats quantity and unit type without spaces (e.g. 500ML, 2.5KG).
    """
    if not qty or not u_type:
        return ""
    qty_str = f"{int(qty)}" if isinstance(qty, float) and qty.is_integer() else f"{qty}"
    return f"{qty_str}{u_type.upper()}"


def extract_clean_image_url(item):
    """
    Extracts a clean, single image URL string from raw scraped items.
    Handles stringified JSON lists, Python lists, Takealot {size} placeholders,
    and protocol-relative URLs.
    """
    raw_img = (
        item.get('image_url') 
        or item.get('image_urls') 
        or item.get('image') 
        or item.get('imageUrl')
    )
    
    if not raw_img:
        return None

    # Handle stringified JSON arrays e.g. '["https://catalog.sixty60..."]'
    if isinstance(raw_img, str) and raw_img.strip().startswith('['):
        try:
            parsed = json.loads(raw_img)
            if isinstance(parsed, list) and len(parsed) > 0:
                raw_img = parsed[0]
        except Exception:
            pass

    # Handle native Python lists
    if isinstance(raw_img, list) and len(raw_img) > 0:
        raw_img = raw_img[0]

    if not isinstance(raw_img, str) or not raw_img.strip():
        return None

    url = raw_img.strip()

    # Replace Takealot template placeholder
    if '{size}' in url:
        url = url.replace('{size}', 'xlpreview')

    # Add protocol to relative URLs starting with //
    if url.startswith('//'):
        url = f"https:{url}"

    return url


def generate_concept_grouping_key(raw_name, raw_brand, qty, u_type):
    """
    Generates a concept grouping key with space-normalized unit tokens.
    """
    # 1. Normalize spacing (500 ML -> 500ML) and strip accents
    clean_text = unidecode(raw_name).lower()
    clean_text = normalize_unit_spacing(clean_text)
    
    clean_brand = unidecode(raw_brand).lower() if raw_brand else ''

    # 2. Strip specific item brand
    if clean_brand and len(clean_brand) > 1:
        clean_text = clean_text.replace(clean_brand, '')

    # 3. Strip known SA brand names
    for b in KNOWN_BRANDS:
        clean_text = re.sub(rf'\b{b}\b', '', clean_text)

    # 4. Remove unit sizes (e.g. 500ml, 2kg, 800g) and non-alphanumeric chars
    clean_text = re.sub(r'\b\d+(\.\d+)?(kg|g|l|ml|pack|pk|s)?\b', '', clean_text)
    clean_text = re.sub(r'[^a-z0-9\s]', ' ', clean_text)

    # 5. Tokenize, filter noise, and sort
    words = clean_text.split()
    valid_tokens = sorted([w for w in words if w not in STOP_WORDS and not w.isnumeric() and len(w) > 1])

    concept_str = " ".join(valid_tokens)
    unit_str = format_unit_display(qty, u_type)
    return f"{concept_str} | {unit_str}"


def generate_generic_master_title(raw_name, qty, u_type):
    """Generates a clean, accent-free title for the Master Product."""
    clean_title = unidecode(raw_name).strip()
    return clean_title.title()

def generate_concept_grouping_key(raw_name, raw_brand, qty, u_type):
    # 1. Normalize spacing (500 ML -> 500ML) and strip accents
    clean_text = unidecode(raw_name).lower()
    clean_text = normalize_unit_spacing(clean_text)
    
    # 2. Phrase Normalization (e.g., 'zero sugar' -> 'zero', 'no sugar' -> 'zero')
    clean_text = re.sub(r'\b(zero sugar|no sugar)\b', 'zero', clean_text)
    
    clean_brand = unidecode(raw_brand).lower() if raw_brand else ''

    # 3. Strip specific item brand
    if clean_brand and len(clean_brand) > 1:
        clean_text = clean_text.replace(clean_brand, '')

    # 4. Strip known SA brand names
    for b in KNOWN_BRANDS:
        clean_text = re.sub(rf'\b{b}\b', '', clean_text)

    # 5. Remove unit sizes and non-alphanumeric chars
    clean_text = re.sub(r'\b\d+(\.\d+)?(kg|g|l|ml|pack|pk|s)?\b', '', clean_text)
    clean_text = re.sub(r'[^a-z0-9\s]', ' ', clean_text)

    # 6. Tokenize, filter noise, and sort
    words = clean_text.split()
    valid_tokens = sorted([w for w in words if w not in STOP_WORDS and not w.isnumeric() and len(w) > 1])

    concept_str = " ".join(valid_tokens)
    unit_str = format_unit_display(qty, u_type)
    return f"{concept_str} | {unit_str}"


def process_and_sync_data(raw_items):
    print(f"Processing {len(raw_items)} scraped items...")
    master_groups = {} 

    # 1. GROUPING PHASE
    for item in raw_items:
        raw_name = item.get('name')
        if not raw_name:
            continue

        # Transliterate accents and remove spacing between number & unit (500 ML -> 500ML)
        clean_name = unidecode(raw_name).strip()
        clean_name = normalize_unit_spacing(clean_name)
        
        raw_brand = item.get('brand')
        if not raw_brand or not str(raw_brand).strip():
            raw_brand = clean_name.split(' ')[0]

        clean_brand = unidecode(str(raw_brand)).strip()

        qty, u_type, pack_count = extract_unit_info(clean_name)
        if not qty or not u_type:
            continue
            
        group_key = generate_concept_grouping_key(clean_name, clean_brand, qty, u_type)
        brand_display = clean_brand if clean_brand else clean_name.split(' ')[0]
        
        clean_img = extract_clean_image_url(item)

        if group_key not in master_groups:
            master_groups[group_key] = {
                "master_data": {
                    "Id": str(uuid.uuid4()),
                    "Name": clean_name.title(), 
                    "Brand": brand_display.title(),  
                    "UnitQuantity": qty,
                    "UnitType": u_type.upper(), # Saved as uppercase 'ML' or 'G'
                    "Category": item.get('category'),
                    "ImageUrl": clean_img
                },
                "offers": []
            }
        else:
            current_name = master_groups[group_key]["master_data"]["Name"]
            if len(clean_name) < len(current_name):
                master_groups[group_key]["master_data"]["Name"] = clean_name.title()
            
            # Backfill image if missing in current group
            if not master_groups[group_key]["master_data"]["ImageUrl"] and clean_img:
                master_groups[group_key]["master_data"]["ImageUrl"] = clean_img

        # Safety check for null in_stock values
        raw_in_stock = item.get('in_stock')
        is_in_stock = True if raw_in_stock is None else bool(raw_in_stock)

        # Append retailer offer with clean_name (retaining full branded title)
        master_groups[group_key]["offers"].append({
            "Id": str(uuid.uuid4()),
            "StoreName": item.get('source', '').lower(),
            "StoreItemId": str(item.get('source_item_id', '')),
            "RawStoreTitle": clean_name,
            "Price": item.get('price', 0),
            "OriginalPrice": item.get('original_price'),
            "InStock": is_in_stock
        })

    print(f"Grouped into {len(master_groups)} unique Master Products.")

    # 2. DATABASE UPSERT PHASE
    conn = psycopg2.connect(**DB_CONFIG)
    cur = conn.cursor()

    try:
        # Clear old data before inserting newly normalized groups
        print("Clearing old Master Products and Retailer Offers from database...")
        cur.execute('TRUNCATE TABLE "RetailerOffers", "MasterProducts" RESTART IDENTITY CASCADE;')

        master_tuples = []
        offer_tuples = []
        
        now = datetime.now(timezone.utc)

        for group in master_groups.values():
            m = group["master_data"]
            master_tuples.append((
                m["Id"], m["Name"], m["Brand"], m["UnitQuantity"], 
                m["UnitType"], m["Category"], m["ImageUrl"]
            ))

            for o in group["offers"]:
                offer_tuples.append((
                    o["Id"], m["Id"], o["StoreName"], o["StoreItemId"], 
                    o["RawStoreTitle"], o["Price"], o["OriginalPrice"], o["InStock"], now
                ))

        print("Inserting fresh Master Products...")
        execute_values(cur, """
            INSERT INTO "MasterProducts" ("Id", "Name", "Brand", "UnitQuantity", "UnitType", "Category", "ImageUrl")
            VALUES %s
        """, master_tuples)

        print("Inserting fresh Retailer Offers...")
        execute_values(cur, """
            INSERT INTO "RetailerOffers" 
            ("Id", "MasterProductId", "StoreName", "StoreItemId", "RawStoreTitle", "Price", "OriginalPrice", "InStock", "LastScrapedAt")
            VALUES %s
        """, offer_tuples)

        conn.commit()
        print("Successfully wiped old tables and inserted fresh Master Products & Offers!")

    except Exception as e:
        conn.rollback()
        print(f"Database error during sync: {e}")
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    input_file = "./normalized/products.jsonl" 
    
    if not os.path.exists(input_file):
        print(f"Error: Could not find {input_file}")
        exit(1)

    print(f"Reading from {input_file}...")
    
    scraped_data = []
    with open(input_file, 'r', encoding='utf-8') as f:
        for line in f:
            if line.strip():
                item = json.loads(line)
                scraped_data.append(item)

    process_and_sync_data(scraped_data)