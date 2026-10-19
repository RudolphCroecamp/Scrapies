
import json
from pathlib import Path
from urllib.parse import urlencode, urlsplit, urlunsplit

import scrapy


CATEGORY_URLS = [
    "https://www.woolworths.co.za/browse/food-south-africa/fruit-vegetables-salads",
    "https://www.woolworths.co.za/browse/food-south-africa/meat-poultry-fish",
    "https://www.woolworths.co.za/browse/food-south-africa/milk-dairy-eggs",
    "https://www.woolworths.co.za/browse/food-south-africa/ready-meals",
    "https://www.woolworths.co.za/browse/food-south-africa/deli-entertaining",
    "https://www.woolworths.co.za/browse/food-south-africa/food-to-go",
    "https://www.woolworths.co.za/browse/food-south-africa/bakery",
    "https://www.woolworths.co.za/browse/food-south-africa/puddings-desserts",
    "https://www.woolworths.co.za/browse/food-south-africa/frozen-food",
    "https://www.woolworths.co.za/browse/food-south-africa/pantry",
    "https://www.woolworths.co.za/browse/food-south-africa/chocolates-sweets-snacks",
    "https://www.woolworths.co.za/browse/food-south-africa/beverages-juices",
    "https://www.woolworths.co.za/browse/food-south-africa/pets",
    "https://www.woolworths.co.za/browse/food-south-africa/absolute-pets",
    "https://www.woolworths.co.za/browse/food-south-africa/household",
    "https://www.woolworths.co.za/browse/food-south-africa/cleaning",
    "https://www.woolworths.co.za/browse/food-south-africa/toiletries-health",
    "https://www.woolworths.co.za/browse/food-south-africa/kids",
    "https://www.woolworths.co.za/browse/food-south-africa/baby",
]


class WoolworthsSpider(scrapy.Spider):
    name = "woolworths"
    allowed_domains = ["woolworths.co.za"]

    custom_settings = {
        # Use this only under your existing authorization.
        "ROBOTSTXT_OBEY": False,

        # Final JSON files are written after all categories are merged.
        "FEEDS": {},
    }

    PAGE_SIZE = 24
    CURRENCY = "ZAR"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Keyed by product ID, so each product is stored only once.
        self.products = {}

        self.category_totals = {}

        # Prevent accidentally requesting the same listing page repeatedly.
        self.seen_page_signatures = {
            category_url: set()
            for category_url in CATEGORY_URLS
        }

    async def start(self):
        """Start at page 1 for each category."""
        for category_url in CATEGORY_URLS:
            yield self.make_page_request(category_url, 1)

    def make_page_request(self, category_url, page_number):
        """Build a category pagination URL."""
        parts = urlsplit(category_url)

        query = dict(
            item.split("=", 1)
            for item in parts.query.split("&")
            if item and "=" in item
        )
        query["page"] = str(page_number)

        page_url = urlunsplit((
            parts.scheme,
            parts.netloc,
            parts.path,
            urlencode(query),
            parts.fragment,
        ))

        return scrapy.Request(
            url=page_url,
            callback=self.parse_category,
            meta={
                "category_url": category_url,
                "page_number": page_number,
            },
            dont_filter=True,
        )

    @staticmethod
    def extract_initial_state(html):
        """Extract the JSON assigned to window.__INITIAL_STATE__."""
        marker = "window.__INITIAL_STATE__"
        marker_position = html.find(marker)

        if marker_position == -1:
            return None

        equals_position = html.find("=", marker_position + len(marker))

        if equals_position == -1:
            return None

        json_text = html[equals_position + 1:].lstrip()

        try:
            state, _ = json.JSONDecoder().raw_decode(json_text)
            return state
        except json.JSONDecodeError:
            return None

    @staticmethod
    def to_number(value):
        """Convert a numeric value to a JSON-friendly number."""
        if value is None or value == "":
            return None

        try:
            number = float(value)
        except (TypeError, ValueError):
            return None

        if number.is_integer():
            return int(number)

        return number

    @classmethod
    def get_primary_price(cls, price_lists):
        """Prefer p10, then p30, then p60."""
        for field in ("p10", "p30", "p60"):
            value = price_lists.get(field)

            if value is not None and value > 0:
                return value

        # Retain a zero price if all available values are zero.
        for field in ("p10", "p30", "p60"):
            value = price_lists.get(field)

            if value is not None:
                return value

        return None

    def parse_category(self, response):
        category_url = response.meta["category_url"]
        page_number = response.meta["page_number"]

        state = self.extract_initial_state(response.text)

        if not state:
            self.logger.error(
                "Could not extract initial state: %s",
                response.url,
            )
            return

        listing_response = (
            state.get("plpReducer", {})
            .get("data", {})
            .get("response", {})
        )

        results = listing_response.get("results", [])
        total_results = listing_response.get("total_num_results")

        if total_results is not None:
            self.category_totals[category_url] = total_results

        if not results:
            self.logger.warning(
                "No products found for %s, page %s",
                category_url,
                page_number,
            )
            return

        # Detect a repeated page to avoid an accidental pagination loop.
        page_signature = tuple(
            str(result.get("data", {}).get("id", ""))
            for result in results
        )

        signatures = self.seen_page_signatures[category_url]

        if page_signature in signatures:
            self.logger.warning(
                "Repeated page detected for %s, page %s. Stopping.",
                category_url,
                page_number,
            )
            return

        signatures.add(page_signature)

        for result in results:
            data = result.get("data") or {}

            product_id = data.get("id")

            if product_id is None or str(product_id).strip() == "":
                continue

            product_id = str(product_id)
            name = data.get("description") or ""

            raw_prices = data.get("price_lists") or {}

            # Woolworths listing data normally provides these price fields
            # directly on the product's data object.
            price_lists = {
                field: self.to_number(data.get(field))
                for field in (
                    "p10",
                    "p30",
                    "p60",
                    "p10_wp",
                    "p30_wp",
                    "p60_wp",
                )
            }

            price = self.get_primary_price(price_lists)

            product_path = data.get("url") or ""
            product_url = (
                response.urljoin(product_path)
                if product_path
                else ""
            )

            image_url = data.get("image_url") or ""

            # Keep exactly the requested product fields.
            product = {
                "product_id": product_id,
                "name": name,
                "description": data.get("description") or "",
                "brand": data.get("brand") or "",
                "product_url": product_url,
                "image_url": image_url,
                "currency": self.CURRENCY,
                "price_lists": price_lists,
                "promo": data.get("promo") or [],
                "badges": data.get("badges") or {},
                "stock_available": data.get("stockAvailable", 0),
                "discovered_in_categories": [category_url],
                "price": price,
            }

            existing = self.products.get(product_id)

            if existing is None:
                self.products[product_id] = product
            else:
                # Merge category membership for products appearing in
                # more than one category.
                if (
                    category_url
                    not in existing["discovered_in_categories"]
                ):
                    existing["discovered_in_categories"].append(
                        category_url
                    )

                # Fill missing values without overwriting existing data.
                for field in (
                    "name",
                    "description",
                    "brand",
                    "product_url",
                    "image_url",
                ):
                    if not existing.get(field) and product.get(field):
                        existing[field] = product[field]

                # Fill missing price fields if another listing has them.
                for field, value in price_lists.items():
                    if (
                        existing["price_lists"].get(field) is None
                        and value is not None
                    ):
                        existing["price_lists"][field] = value

                if existing.get("price") is None:
                    existing["price"] = self.get_primary_price(
                        existing["price_lists"]
                    )

                if not existing.get("promo") and product["promo"]:
                    existing["promo"] = product["promo"]

                if not existing.get("badges") and product["badges"]:
                    existing["badges"] = product["badges"]

        self.logger.info(
            "Category: %s | Page: %s | Page products: %s | "
            "Unique products collected: %s",
            category_url.rsplit("/", 1)[-1],
            page_number,
            len(results),
            len(self.products),
        )

        # Continue pagination until the reported result count is reached.
        if total_results is not None:
            if page_number * self.PAGE_SIZE >= total_results:
                return

        if len(results) < self.PAGE_SIZE:
            return

        yield self.make_page_request(category_url, page_number + 1)

    def closed(self, reason):
        products = list(self.products.values())
        products.sort(key=lambda product: product["product_id"])

        # 1. Save only product information.
        items_path = Path("woolworths_items.json")

        items_path.write_text(
            json.dumps(products, ensure_ascii=False),
            encoding="utf-8",
        )

        # 2. Save crawl summary and category totals separately.
        results_path = Path("woolworths_results.json")

        category_totals = {
            url.rsplit("/", 1)[-1]: total
            for url, total in self.category_totals.items()
        }

        results = {
            "product_count": len(products),
            "category_count": len(CATEGORY_URLS),
            "category_totals": category_totals,
        }

        results_path.write_text(
            json.dumps(results, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        self.logger.info("Crawl finished: %s", reason)
        self.logger.info(
            "Saved %s unique products to %s",
            len(products),
            items_path.resolve(),
        )
        self.logger.info(
            "Saved crawl summary to %s",
            results_path.resolve(),
        )
