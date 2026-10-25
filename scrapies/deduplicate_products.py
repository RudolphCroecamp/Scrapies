import json
from pathlib import Path


FILES = [
    "checkers_items.json",
    "picknpay_items.json",
    "shoprite_items.json",
    "woolworths_items.json",
    "takealot_groceries.jsonl",
]

OUTPUT_DIR = Path("deduplicated")


def read_products(file_path):
    """Read JSON arrays, JSON objects, or JSONL files."""
    text = file_path.read_text(encoding="utf-8-sig").strip()

    if not text:
        return []

    try:
        data = json.loads(text)

        if isinstance(data, list):
            return data

        if isinstance(data, dict):
            for key in ("products", "items", "results", "data"):
                if isinstance(data.get(key), list):
                    return data[key]

            return [data]

    except json.JSONDecodeError:
        products = []

        for line_number, line in enumerate(
            text.splitlines(), start=1
        ):
            if not line.strip():
                continue

            try:
                products.append(json.loads(line))
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"Invalid JSON on line {line_number}: {error}"
                ) from error

        return products

    raise ValueError("Unsupported JSON structure.")


def get_product_id(product, filename):
    """Get the correct product ID field for each retailer."""
    if not isinstance(product, dict):
        return None

    if filename.lower() == "picknpay_items.json":
        field = "product_code"
    else:
        field = "product_id"

    value = product.get(field)

    if value is None or isinstance(value, (dict, list)):
        return None

    value = str(value).strip()

    return value if value else None


def remove_duplicates(products, filename):
    """Remove duplicate IDs while preserving the first occurrence."""
    seen_ids = set()
    unique_products = []
    duplicates_removed = 0
    missing_ids = 0

    for product in products:
        product_id = get_product_id(product, filename)

        # Preserve records without a usable ID.
        if product_id is None:
            unique_products.append(product)
            missing_ids += 1
            continue

        if product_id in seen_ids:
            duplicates_removed += 1
            continue

        seen_ids.add(product_id)
        unique_products.append(product)

    return unique_products, duplicates_removed, missing_ids


def save_products(products, output_path):
    """Preserve the input file's JSON or JSONL format."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if output_path.suffix.lower() == ".jsonl":
        with output_path.open(
            "w", encoding="utf-8", newline="\n"
        ) as file:
            for product in products:
                file.write(
                    json.dumps(product, ensure_ascii=False) + "\n"
                )
    else:
        with output_path.open("w", encoding="utf-8") as file:
            json.dump(
                products,
                file,
                ensure_ascii=False,
                indent=2,
            )
            file.write("\n")


def main():
    total_read = 0
    total_removed = 0
    total_kept = 0

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    for filename in FILES:
        file_path = Path(filename)

        if not file_path.exists():
            print(f"[SKIP] File not found: {filename}")
            continue

        try:
            products = read_products(file_path)

            unique_products, removed, missing = remove_duplicates(
                products, filename
            )

            output_path = OUTPUT_DIR / file_path.name
            save_products(unique_products, output_path)

            total_read += len(products)
            total_removed += removed
            total_kept += len(unique_products)

            id_field = (
                "product_code"
                if filename == "picknpay_items.json"
                else "product_id"
            )

            print(f"\nFile: {filename}")
            print(f"  Products read: {len(products):,}")
            print(f"  Duplicates removed: {removed:,}")
            print(f"  Products kept: {len(unique_products):,}")
            print(f"  ID field: {id_field}")
            print(f"  Missing IDs preserved: {missing:,}")
            print(f"  Output: {output_path}")

        except (OSError, ValueError) as error:
            print(f"[ERROR] {filename}: {error}")

    print("\n========== SUMMARY ==========")
    print(f"Total products read: {total_read:,}")
    print(f"Total duplicates removed: {total_removed:,}")
    print(f"Total products kept: {total_kept:,}")
    print(f"Output directory: {OUTPUT_DIR.resolve()}")


if __name__ == "__main__":
    main()
