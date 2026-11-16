import json
import os
import pandas as pd

# Support both standard and alternative folder spellings
POSSIBLE_PATHS = [
    "./normalized/products.jsonl",
    "./nomalised/products.jsonl",
]


def find_input_file():
    for path in POSSIBLE_PATHS:
        if os.path.exists(path):
            return path
    raise FileNotFoundError(f"Could not find products.jsonl in: {POSSIBLE_PATHS}")


def extract_effective_url(row):
    top_url = row.get("source_url") or row.get("product_url")
    if isinstance(top_url, str) and top_url.strip():
        return top_url.strip()

    raw_data = row.get("raw_data")
    if isinstance(raw_data, dict):
        nested_url = raw_data.get("source_url") or raw_data.get("product_url")
        if isinstance(nested_url, str) and nested_url.strip():
            return nested_url.strip()

    return None


def analyze_catalog(filepath):
    print(f"Loading data from {filepath}...\n")
    records = []
    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                records.append(json.loads(line))

    if not records:
        print("File is empty.")
        return

    df = pd.DataFrame(records)

    # Normalize key fields for analysis
    df["source"] = df["source"].fillna("unknown").astype(str).str.lower().str.strip()
    df["price"] = pd.to_numeric(df["price"], errors="coerce")
    
    # Convert original_price from cents to Rand
    df["original_price"] = pd.to_numeric(df.get("original_price"), errors="coerce") / 100.0
    
    df["effective_url"] = df.apply(extract_effective_url, axis=1)
    df["has_url"] = df["effective_url"].notna()
    df["has_image"] = df.get("image_urls", pd.Series([None] * len(df))).apply(
        lambda x: isinstance(x, list) and len(x) > 0
    )
    df["has_brand"] = df.get("brand", pd.Series([None] * len(df))).apply(
        lambda x: isinstance(x, str) and bool(x.strip())
    )
    df["is_discounted"] = (
        df["original_price"].notna()
        & df["price"].notna()
        & (df["original_price"] > df["price"])
    )
    df["discount_pct"] = 0.0
    mask = df["is_discounted"]
    df.loc[mask, "discount_pct"] = (
        (df.loc[mask, "original_price"] - df.loc[mask, "price"])
        / df.loc[mask, "original_price"]
        * 100
    )

    # 1. OVERVIEW & DATA HEALTH
    print("=" * 60)
    print("1. CATALOG OVERVIEW & DATA COMPLETENESS")
    print("=" * 60)
    total = len(df)
    print(f"Total Scraped Records : {total:,}")
    print(f"Unique Retailers      : {df['source'].nunique()}")
    print(f"Valid Prices (> R0)   : {(df['price'] > 0).sum():,} ({(df['price'] > 0).mean()*100:.1f}%)")
    print(f"Has Brand             : {df['has_brand'].sum():,} ({df['has_brand'].mean()*100:.1f}%)")
    print(f"Has Image URL         : {df['has_image'].sum():,} ({df['has_image'].mean()*100:.1f}%)")
    print(f"Has Product/Source URL: {df['has_url'].sum():,} ({df['has_url'].mean()*100:.1f}%)")
    if "in_stock" in df.columns:
        in_stock_count = df["in_stock"].fillna(True).astype(bool).sum()
        print(f"In Stock              : {in_stock_count:,} ({in_stock_count/total*100:.1f}%)")

    # 2. RETAILER BREAKDOWN
    print("\n" + "=" * 60)
    print("2. BREAKDOWN BY RETAILER")
    print("=" * 60)
    store_summary = (
        df.groupby("source")
        .agg(
            items=("name", "count"),
            avg_price=("price", "mean"),
            median_price=("price", "median"),
            min_price=("price", "min"),
            max_price=("price", "max"),
            on_sale=("is_discounted", "sum"),
            url_coverage_pct=("has_url", lambda s: s.mean() * 100),
            img_coverage_pct=("has_image", lambda s: s.mean() * 100),
        )
        .sort_values("items", ascending=False)
    )
    print(store_summary.round(2).to_string())

    # 3. OVERALL PRICE DISTRIBUTION
    print("\n" + "=" * 60)
    print("3. PRICE DISTRIBUTION (ZAR)")
    print("=" * 60)
    valid_prices = df[df["price"] > 0]["price"]
    stats = valid_prices.describe(percentiles=[0.1, 0.25, 0.5, 0.75, 0.9, 0.99])
    for label, val in stats.items():
        print(f"  {label:<8}: {val:,.2f}")

    # 4. PROMOTIONS & DISCOUNTS
    print("\n" + "=" * 60)
    print("4. PROMOTIONS & DISCOUNTS")
    print("=" * 60)
    discounted_df = df[df["is_discounted"]]
    print(f"Total Discounted Items: {len(discounted_df):,} ({len(discounted_df)/total*100:.1f}% of catalog)")
    if not discounted_df.empty:
        print(f"Average Discount      : {discounted_df['discount_pct'].mean():.1f}%")
        print(f"Median Discount       : {discounted_df['discount_pct'].median():.1f}%")
        print("\nTop 5 Deepest Discounts:")
        top_deals = discounted_df.sort_values("discount_pct", ascending=False).head(5)
        for _, r in top_deals.iterrows():
            print(
                f"  - [{r['source']}] {r['name'][:45]:<45} | "
                f"R{r['price']:.2f} (was R{r['original_price']:.2f}, -{r['discount_pct']:.0f}%)"
            )

    # 5. TOP BRANDS & CATEGORIES
    print("\n" + "=" * 60)
    print("5. TOP 15 BRANDS")
    print("=" * 60)
    top_brands = (
        df[df["has_brand"]]["brand"]
        .astype(str)
        .str.strip()
        .value_counts()
        .head(15)
    )
    for brand, count in top_brands.items():
        print(f"  {brand:<30}: {count:,}")

    if "category" in df.columns:
        print("\n" + "=" * 60)
        print("6. TOP 15 RAW CATEGORIES")
        print("=" * 60)
        top_cats = (
            df["category"]
            .dropna()
            .astype(str)
            .str.strip()
            .value_counts()
            .head(15)
        )
        for cat, count in top_cats.items():
            print(f"  {cat[:45]:<45}: {count:,}")

    # 7. DATA ANOMALIES / OUTLIERS TO CHECK
    print("\n" + "=" * 60)
    print("7. POTENTIAL DATA ANOMALIES")
    print("=" * 60)
    zero_or_null_price = df[df["price"].isna() | (df["price"] <= 0)]
    extreme_price = df[df["price"] > 5000]
    duplicate_ids = df["record_id"].duplicated().sum() if "record_id" in df.columns else 0

    print(f"Missing or R0.00 Price : {len(zero_or_null_price):,}")
    print(f"Items > R5,000         : {len(extreme_price):,}")
    print(f"Duplicate record_id    : {duplicate_ids:,}")

    if not extreme_price.empty:
        print("\nHighest Priced Items:")
        for _, r in extreme_price.sort_values("price", ascending=False).head(5).iterrows():
            print(f"  - [{r['source']}] {r['name'][:50]:<50} | R{r['price']:,.2f}")


if __name__ == "__main__":
    filepath = find_input_file()
    analyze_catalog(filepath)