
import json
import re
import unicodedata
from pathlib import Path
from urllib.parse import urljoin, urldefrag

import scrapy


class CheckersSpider(scrapy.Spider):
    name = "checkers"
    allowed_domains = ["www.checkers.co.za"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        project_root = Path(__file__).resolve().parents[2]
        urls_file = project_root / "checkers__grandfather_url.txt"

        if not urls_file.exists():
            raise FileNotFoundError(
                f"URL list not found: {urls_file}"
            )

        with urls_file.open("r", encoding="utf-8") as file:
            self.start_urls = list(
                dict.fromkeys(
                    line.strip()
                    for line in file
                    if line.strip().startswith(
                        "https://www.checkers.co.za/"
                    )
                )
            )

        self.seen_products = set()
        self.scheduled_urls = set()

        self.logger.info(
            "Loaded %s starting category URLs from %s",
            len(self.start_urls),
            urls_file,
        )

    def start_requests(self):
        for url in self.start_urls:
            normalized_url = self.normalize_url(url)

            if normalized_url in self.scheduled_urls:
                continue

            self.scheduled_urls.add(normalized_url)

            yield scrapy.Request(
                url=normalized_url,
                callback=self.parse,
                meta={"depth": 0},
            )

    @staticmethod
    def normalize_url(url):
        url, _ = urldefrag(url)
        return url.rstrip("/")

    @staticmethod
    def slugify_category(name):
        """Convert a category name to the observed Checkers URL slug."""
        name = name.strip().lower()
        name = name.replace("&", " and ")
        name = name.replace("+", " and ")

        name = unicodedata.normalize("NFKD", name)
        name = name.encode("ascii", "ignore").decode("ascii")

        name = re.sub(r"[^a-z0-9]+", "-", name)

        return name.strip("-")

    @staticmethod
    def find_category_tree(data):
        """Find displayCategoryTree anywhere in the JSON structure."""
        if isinstance(data, dict):
            tree = data.get("displayCategoryTree")

            if isinstance(tree, list) and tree:
                return tree

            for value in data.values():
                result = CheckersSpider.find_category_tree(value)

                if result:
                    return result

        elif isinstance(data, list):
            for item in data:
                result = CheckersSpider.find_category_tree(item)

                if result:
                    return result

        return None

    def discover_category_urls(self, categories, ancestors=None):
        """
        Recursively construct category URLs.

        Root:
        /department/root-name-1-ID

        Child:
        /department/root-name/child-name-2-ID

        Grandchild:
        /department/root-name/child-name/grandchild-name-3-ID
        """
        if ancestors is None:
            ancestors = []

        for category in categories or []:
            if not isinstance(category, dict):
                continue

            category_id = category.get("id")
            name = category.get("name")
            level = category.get("level")

            if not category_id or not name or level is None:
                continue

            slug = self.slugify_category(name)

            if not slug:
                continue

            segment = f"{slug}-{level}-{category_id}"

            if ancestors:
                path = "/".join(ancestors + [segment])
            else:
                path = segment

            category_url = (
                "https://www.checkers.co.za/department/"
                + path
            )

            normalized_url = self.normalize_url(category_url)

            if normalized_url not in self.scheduled_urls:
                self.scheduled_urls.add(normalized_url)

                self.logger.info(
                    "Discovered category level %s: %s",
                    level,
                    normalized_url,
                )

                yield normalized_url

            # Continue down the category tree regardless of
            # whether the current category has products.
            yield from self.discover_category_urls(
                category.get("displayCategories") or [],
                ancestors + [slug],
            )

    def parse(self, response):
        depth = response.meta.get("depth", 0)

        self.logger.info(
            "Crawling depth %s: %s",
            depth,
            response.url,
        )

        json_count = 0
        html_count = 0
        duplicate_count = 0

        # --------------------------------------------------
        # 1. Read __NEXT_DATA__
        # --------------------------------------------------
        next_data = {}

        raw = response.css(
            "script#__NEXT_DATA__::text"
        ).get()

        if raw:
            try:
                next_data = json.loads(raw)
            except json.JSONDecodeError:
                self.logger.warning(
                    "Invalid __NEXT_DATA__ JSON on %s",
                    response.url,
                )

        else:
            self.logger.warning(
                "__NEXT_DATA__ not found on %s",
                response.url,
            )

        # --------------------------------------------------
        # 2. Discover child categories recursively
        # --------------------------------------------------
        tree = self.find_category_tree(next_data)

        if tree:
            discovered_count = 0

            for category_url in self.discover_category_urls(tree):
                discovered_count += 1

                yield scrapy.Request(
                    url=category_url,
                    callback=self.parse,
                    meta={"depth": depth + 1},
                )

            self.logger.info(
                "Discovered %s new category URLs from %s",
                discovered_count,
                response.url,
            )
        else:
            self.logger.debug(
                "No displayCategoryTree found on %s",
                response.url,
            )

        # --------------------------------------------------
        # 3. Extract structured JSON products
        # --------------------------------------------------
        page_props = (
            next_data.get("props", {})
            .get("pageProps", {})
            .get("pageProps", {})
        )

        departments = (
            page_props.get("hydratedDepartments") or []
        )

        for department in departments:
            if not isinstance(department, dict):
                continue

            department_name = department.get(
                "name", "Unknown"
            )

            for product in department.get("products") or []:
                if not isinstance(product, dict):
                    continue

                product_id = product.get("id")
                article_number = product.get("articleNumber")

                dedupe_key = self.product_key(
                    product_id,
                    article_number,
                )

                if (
                    dedupe_key
                    and dedupe_key in self.seen_products
                ):
                    duplicate_count += 1
                    continue

                if dedupe_key:
                    self.seen_products.add(dedupe_key)

                barcodes = product.get("barcodes")
                barcode = (
                    barcodes[0]
                    if isinstance(barcodes, list)
                    and barcodes
                    else None
                )

                json_count += 1

                yield {
                    "product_id": product_id,
                    "name": product.get("name"),
                    "display_name": product.get(
                        "displayName"
                    ),
                    "description": product.get(
                        "shortDescription"
                    ),
                    "brand": product.get("brand"),
                    "department": department_name,
                    "source_url": response.url,
                    "price": product.get("price"),
                    "currency": product.get("currency"),
                    "old_price": product.get("oldPrice"),
                    "discounted_price": product.get(
                        "discountedPrice"
                    ),
                    "is_on_promotion": product.get(
                        "isOnPromotion"
                    ),
                    "in_stock": not product.get(
                        "outOfStock", True
                    ),
                    "is_active": product.get("active"),
                    "barcode": barcode,
                    "article_number": article_number,
                    "image_url": product.get("imageURL"),
                    "product_card_image_url": product.get(
                        "imageProductCardURL"
                    ),
                    "service_option": product.get(
                        "serviceOptionId"
                    ),
                    "fulfilment_pattern": product.get(
                        "fulfilmentPattern"
                    ),
                    "attributes": product.get(
                        "attributes", []
                    ),
                    "extraction_method": (
                        "hydrated_departments"
                    ),
                }

        # --------------------------------------------------
        # 4. Extract rendered HTML product cards
        # --------------------------------------------------
        for product in self.parse_product_cards(response):
            product_id = product.get("product_id")

            dedupe_key = self.product_key(product_id)

            if (
                dedupe_key
                and dedupe_key in self.seen_products
            ):
                duplicate_count += 1
                continue

            if dedupe_key:
                self.seen_products.add(dedupe_key)

            html_count += 1
            yield product

        self.logger.info(
            "Finished: %s | depth=%s | JSON=%s | HTML=%s | "
            "duplicates=%s | unique products seen=%s",
            response.url,
            depth,
            json_count,
            html_count,
            duplicate_count,
            len(self.seen_products),
        )

    @staticmethod
    def product_key(product_id=None, article_number=None):
        if product_id is not None:
            return str(product_id)

        if article_number is not None:
            return str(article_number)

        return None

    def parse_product_cards(self, response):
        for card in response.css(
            "div[class*='product-card_card__']"
        ):
            link = card.css(
                'a[data-testid$="-product-card-link"]'
            )

            if not link:
                link = card.css('a[href^="/product/"]')

            if not link:
                continue

            href = link.attrib.get("href", "")
            test_id = link.attrib.get("data-testid", "")

            product_id = (
                test_id.removesuffix("-product-card-link")
                if test_id
                else None
            )

            name = (
                link.attrib.get("aria-label")
                or link.attrib.get("title")
                or card.css(
                    "p[class*='product-card_product-name']"
                    "::text"
                ).get()
            )

            price = None

            price_block = card.css(
                "p[class*='price-display_price-text']"
            )

            if price_block:
                full = price_block[0].css(
                    "span[class*='price-display_full']"
                    "::text"
                ).get(default="").strip()

                half = price_block[0].css(
                    "span[class*='price-display_half']"
                    "::text"
                ).get(default="").strip()

                if full:
                    price = f"{full}{half}"

            image_url = (
                card.css("img::attr(src)").get()
                or card.css("img::attr(data-src)").get()
            )

            if image_url:
                image_url = urljoin(
                    response.url, image_url
                )

            promotion = card.css(
                "[class*='promotion-badge_save']::text"
            ).get()

            yield {
                "product_id": product_id,
                "name": name.strip() if name else None,
                "product_url": (
                    urljoin(response.url, href)
                    if href else None
                ),
                "price": price,
                "currency": "ZAR" if price else None,
                "image_url": image_url,
                "promotion": (
                    promotion.strip()
                    if promotion else None
                ),
                "source_url": response.url,
                "extraction_method": "html_product_card",
            }
