import json
import os
import re
import uuid
import psycopg2
from psycopg2.extras import execute_values
from datetime import datetime, timezone
from unidecode import unidecode
from dotenv import load_dotenv
from category_normalizer import normalize_category

load_dotenv()
# Database Connection
# DB_CONFIG = {
#     "dbname": "scrapies",
#     "user": "postgres",
#     "password": "wZnU4tMI8N979b_aMPZ7r1wEh4BaNuhXkWyozA0OwVo",
#     "host": "localhost",
#     "port": "5432"
# }



DB_CONFIG = {
    "dbname": os.getenv("DB_NAME"),
    "user": os.getenv("DB_USER"),
    "password": os.getenv("DB_PASSWORD"),
    "host": os.getenv("DB_HOST"),
    "port": os.getenv("DB_PORT", "5432")
}

# 1. Load KNOWN_BRANDS
KNOWN_BRANDS = set()
if os.path.exists("brands.txt"):
    with open("brands.txt", "r", encoding="utf-8") as f:
        KNOWN_BRANDS = {
            unidecode(line.strip().strip(' \t\n\r"\'').lower()) 
            for line in f 
            if line.strip()
        }
else:
    KNOWN_BRANDS = {
        "nescafe", "jacobs", "douwe egberts", "ricoffy", "frisco", "moccona",
        "sasko", "golden cloud", "snowflake", "white star", "ace", "iwisa",
        "selati", "huletts", "clover", "parmalat", "fairmont", "first choice",
        "sunfoil", "excella", "d'lite", "knorr", "robertsons", "rajah",
        "checkers", "housebrand", "pnp", "no name", "woolworths", "takealot",
        "shoprite", "sixty60"
    }

# 2. PRE-COMPILE MASTER BRAND REGEX
if KNOWN_BRANDS:
    sorted_brands = sorted([b for b in KNOWN_BRANDS if b], key=len, reverse=True)
    brand_pattern = r'\b(?:' + '|'.join(re.escape(b) for b in sorted_brands) + r')\b'
    BRAND_REGEX = re.compile(brand_pattern, flags=re.IGNORECASE)
else:
    BRAND_REGEX = None

STOP_WORDS = {
    "jar", "pouch", "refill", "tin", "can", "bottle", "fresh", "premium", 
    "super", "value", "choice", "brand", "housebrand", "no name", "special", 
    "promo", "pack", "pk", "box", "tub", "sachet", "tray",
    "flavoured", "flavored", "flavour", "flavor", "flav", 
    "sports", "drink", "kids", "concentrate", "soft", "packet", "instant"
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
    if not text:
        return ""
    return re.sub(r'(\d+(?:\.\d+)?)\s+(kg|g|l|ml)\b', r'\1\2', text, flags=re.IGNORECASE)


def format_unit_display(qty, u_type):
    if not qty or not u_type:
        return ""
    qty_str = f"{int(qty)}" if isinstance(qty, float) and qty.is_integer() else f"{qty}"
    return f"{qty_str}{u_type.upper()}"


def extract_clean_image_url(item):
    raw_img = (
        item.get('image_url') 
        or item.get('image_urls') 
        or item.get('image') 
        or item.get('imageUrl')
    )
    
    if not raw_img:
        return None

    if isinstance(raw_img, str) and raw_img.strip().startswith('['):
        try:
            parsed = json.loads(raw_img)
            if isinstance(parsed, list) and len(parsed) > 0:
                raw_img = parsed[0]
        except Exception:
            pass

    if isinstance(raw_img, list) and len(raw_img) > 0:
        raw_img = raw_img[0]

    if not isinstance(raw_img, str) or not raw_img.strip():
        return None

    url = raw_img.strip()
    if '{size}' in url:
        url = url.replace('{size}', 'xlpreview')
    if url.startswith('//'):
        url = f"https:{url}"

    return url


def generate_concept_grouping_key(raw_name, raw_brand, qty, u_type):
    clean_text = unidecode(raw_name).lower()
    clean_text = normalize_unit_spacing(clean_text)
    
    clean_text = re.sub(r'\b(zero sugar|no sugar)\b', 'zero', clean_text)
    clean_brand = unidecode(raw_brand).lower() if raw_brand else ''

    if clean_brand and len(clean_brand) > 1:
        clean_text = clean_text.replace(clean_brand, '')

    if BRAND_REGEX:
        clean_text = BRAND_REGEX.sub('', clean_text)

    clean_text = re.sub(r'\b\d+(\.\d+)?(kg|g|l|ml|pack|pk|s)?\b', '', clean_text)
    clean_text = re.sub(r'[^a-z0-9\s]', ' ', clean_text)

    words = clean_text.split()
    valid_tokens = sorted([w for w in words if w not in STOP_WORDS and not w.isnumeric() and len(w) > 1])

    concept_str = " ".join(valid_tokens)
    unit_str = format_unit_display(qty, u_type)
    return f"{concept_str} | {unit_str}"


def extract_source_url(item):
    """
    Extracts product URLs from top-level fields or nested 'raw_data' dictionaries.
    """
    if not isinstance(item, dict):
        return None

    raw_url = item.get('source_url') or item.get('product_url')

    if not raw_url and isinstance(item.get('raw_data'), dict):
        raw_data = item['raw_data']
        raw_url = raw_data.get('source_url') or raw_data.get('product_url')

    if not raw_url or not isinstance(raw_url, str) or not raw_url.strip():
        return None

    url = raw_url.strip()
    store = str(item.get('source', '')).lower().replace(' ', '').replace('_', '').replace('-', '')

    if not url.startswith('http://') and not url.startswith('https://'):
        if url.startswith('//'):
            url = f"https:{url}"
        else:
            if not url.startswith('/'):
                url = f"/{url}"
                
            if 'picknpay' in store or 'pnp' in store:
                url = f"https://www.pnp.co.za{url}"
            elif 'checkers' in store:
                url = f"https://www.checkers.co.za{url}"
            elif 'shoprite' in store:
                url = f"https://www.shoprite.co.za{url}"
            elif 'woolworth' in store or 'woolies' in store:
                url = f"https://www.woolworths.co.za{url}"
            elif 'takealot' in store:
                url = f"https://www.takealot.com{url}"

    return url


def process_and_sync_data(raw_items):
    print(f"Processing {len(raw_items)} scraped items...")
    master_groups = {} 

    for item in raw_items:
        raw_name = item.get('name')
        if not raw_name:
            continue

        clean_name = unidecode(raw_name).strip()
        clean_name = normalize_unit_spacing(clean_name)
        
        raw_brand = item.get('brand')
        clean_brand = ""
        if BRAND_REGEX:
            brand_match = BRAND_REGEX.search(clean_name) or (BRAND_REGEX.search(str(raw_brand)) if raw_brand else None)
            if brand_match:
                clean_brand = brand_match.group(0).title()

        if not clean_brand:
            if raw_brand and str(raw_brand).strip():
                clean_brand = unidecode(str(raw_brand)).strip().title()
            else:
                clean_brand = clean_name.split(' ')[0].title()

        qty, u_type, pack_count = extract_unit_info(clean_name)
        if not qty or not u_type:
            continue
            
        group_key = generate_concept_grouping_key(clean_name, clean_brand, qty, u_type)
        clean_img = extract_clean_image_url(item)
        main_cat, sub_cat = normalize_category(item.get('category'))

        if group_key not in master_groups:
            master_groups[group_key] = {
                "master_data": {
                    "Id": str(uuid.uuid4()),
                    "Name": clean_name.title(), 
                    "Brand": clean_brand,  
                    "UnitQuantity": qty,
                    "UnitType": u_type.upper(),
                    "Category": main_cat,
                    "SubCategory": sub_cat,
                    "ImageUrl": clean_img
                },
                "offers": []
            }
        else:
            current_name = master_groups[group_key]["master_data"]["Name"]
            if len(clean_name) < len(current_name):
                master_groups[group_key]["master_data"]["Name"] = clean_name.title()
            
            if not master_groups[group_key]["master_data"]["ImageUrl"] and clean_img:
                master_groups[group_key]["master_data"]["ImageUrl"] = clean_img

        raw_in_stock = item.get('in_stock')
        is_in_stock = True if raw_in_stock is None else bool(raw_in_stock)

        master_groups[group_key]["offers"].append({
            "Id": str(uuid.uuid4()),
            "StoreName": item.get('source', '').lower(),
            "StoreItemId": str(item.get('source_item_id', '')),
            "RawStoreTitle": clean_name,
            "Price": item.get('price', 0),
            "OriginalPrice": item.get('original_price'),
            "InStock": is_in_stock,
            "SourceUrl": extract_source_url(item)
        })

    print(f"Grouped into {len(master_groups)} unique Master Products.")

    conn = psycopg2.connect(**DB_CONFIG)
    cur = conn.cursor()

    try:
        print("Clearing old Master Products and Retailer Offers from database...")
        cur.execute('TRUNCATE TABLE "RetailerOffers", "MasterProducts" RESTART IDENTITY CASCADE;')

        master_tuples = []
        offer_tuples = []
        now = datetime.now(timezone.utc)

        for group in master_groups.values():
            m = group["master_data"]
            master_tuples.append((
                m["Id"], m["Name"], m["Brand"], m["UnitQuantity"], 
                m["UnitType"], m["Category"], m["SubCategory"], m["ImageUrl"]
            ))

            for o in group["offers"]:
                offer_tuples.append((
                    o["Id"], m["Id"], o["StoreName"], o["StoreItemId"], 
                    o["RawStoreTitle"], o["Price"], o["OriginalPrice"], o["InStock"],
                    o["SourceUrl"], now
                ))

        valid_urls = sum(1 for o in offer_tuples if o[8] is not None)
        print(f"Successfully extracted valid SourceUrls for {valid_urls} / {len(offer_tuples)} offers.")

        print("Inserting fresh Master Products...")
        execute_values(cur, """
            INSERT INTO "MasterProducts" ("Id", "Name", "Brand", "UnitQuantity", "UnitType", "Category", "SubCategory", "ImageUrl")
            VALUES %s
        """, master_tuples)

        print("Inserting fresh Retailer Offers...")
        execute_values(cur, """
            INSERT INTO "RetailerOffers" 
            ("Id", "MasterProductId", "StoreName", "StoreItemId", "RawStoreTitle", "Price", "OriginalPrice", "InStock", "SourceUrl", "LastScrapedAt")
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