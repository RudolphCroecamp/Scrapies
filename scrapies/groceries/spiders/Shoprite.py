import json
import re
import unicodedata
from pathlib import Path
from urllib.parse import urldefrag, urlparse

import scrapy
from scrapy.http import JsonRequest


class ShopriteSpider(scrapy.Spider):
    name = "shoprite"
    allowed_domains = ["www.shoprite.co.za"]

    api_url = "https://www.shoprite.co.za/api/catalogue/get-products-filter"
    page_size = 16

    custom_settings = {
        # Keep requests polite; the site may throttle or block automated traffic.
        "DOWNLOAD_DELAY": 0.5,
        "RANDOMIZE_DOWNLOAD_DELAY": True,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 2,
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        project_root = Path(__file__).resolve().parents[2]
        urls_file = project_root / "shoprite_url.txt"

        if not urls_file.exists():
            raise FileNotFoundError(f"URL list not found: {urls_file}")

        with urls_file.open("r", encoding="utf-8") as file:
            self.start_urls = list(dict.fromkeys(
                line.strip()
                for line in file
                if line.strip().startswith("https://www.shoprite.co.za/")
            ))

        self.seen_products = set()
        self.scheduled_urls = set()
        self.logger.info("Loaded %s starting category URLs from %s", len(self.start_urls), urls_file)

    async def start(self):
        """Initial requests for Scrapy 2.13 and newer."""
        for url in self.start_urls:
            normalized_url = self.normalize_url(url)
            if normalized_url in self.scheduled_urls:
                continue
            self.scheduled_urls.add(normalized_url)
            yield scrapy.Request(
                url=normalized_url,
                callback=self.parse_category_page,
                errback=self.category_request_failed,
                meta={"depth": 0},
            )

    def start_requests(self):
        for url in self.start_urls:
            normalized_url = self.normalize_url(url)
            if normalized_url in self.scheduled_urls:
                continue
            self.scheduled_urls.add(normalized_url)
            yield scrapy.Request(
                url=normalized_url,
                callback=self.parse_category_page,
                errback=self.category_request_failed,
                meta={"depth": 0},
            )

    @staticmethod
    def normalize_url(url):
        url, _ = urldefrag(url)
        return url.rstrip("/")

    @staticmethod
    def slugify_category(name):
        name = (name or "").strip().lower().replace("&", " and ").replace("+", " and ")
        name = unicodedata.normalize("NFKD", name)
        name = name.encode("ascii", "ignore").decode("ascii")
        return re.sub(r"[^a-z0-9]+", "-", name).strip("-")

    @staticmethod
    def find_category_tree(data):
        if isinstance(data, dict):
            tree = data.get("displayCategoryTree")
            if isinstance(tree, list) and tree:
                return tree
            for value in data.values():
                result = ShopriteSpider.find_category_tree(value)
                if result:
                    return result
        elif isinstance(data, list):
            for item in data:
                result = ShopriteSpider.find_category_tree(item)
                if result:
                    return result
        return None

    def discover_category_urls(self, categories, ancestors=None):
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
            path = "/".join(ancestors + [segment])
            category_url = self.normalize_url(
                "https://www.shoprite.co.za/department/" + path
            )

            if category_url not in self.scheduled_urls:
                self.scheduled_urls.add(category_url)
                self.logger.info("Discovered category level %s: %s", level, category_url)
                yield category_url

            yield from self.discover_category_urls(
                category.get("displayCategories") or [], ancestors + [slug]
            )

    @staticmethod
    def category_details_from_url(url):
        """Read the final category's slug, level and ID from a Shoprite URL."""
        path = urlparse(url).path.rstrip("/")
        segment = path.rsplit("/", 1)[-1]
        match = re.match(r"^(?P<slug>.+)-(?P<level>\d+)-(?P<id>[a-fA-F0-9]{20,})$", segment)
        if not match:
            return None

        slug = match.group("slug")
        # The API payload expects the category name, not its URL slug.
        name = " ".join(word.capitalize() for word in slug.split("-") if word)
        return {
            "id": match.group("id"),
            "level": int(match.group("level")),
            "name": name,
        }

    def parse_category_page(self, response):
        depth = response.meta.get("depth", 0)
        raw = response.css("script#__NEXT_DATA__::text").get()
        next_data = {}

        if raw:
            try:
                next_data = json.loads(raw)
            except json.JSONDecodeError:
                self.logger.warning("Invalid __NEXT_DATA__ JSON on %s", response.url)
        else:
            self.logger.warning("__NEXT_DATA__ not found on %s", response.url)

        tree = self.find_category_tree(next_data)
        if tree:
            discovered_count = 0
            for category_url in self.discover_category_urls(tree):
                discovered_count += 1
                yield scrapy.Request(
                    url=category_url,
                    callback=self.parse_category_page,
                    errback=self.category_request_failed,
                    meta={"depth": depth + 1},
                )
            self.logger.info("Discovered %s category URLs from %s", discovered_count, response.url)

        category = self.category_details_from_url(response.url)
        if not category:
            self.logger.warning(
                "Could not parse category ID/level from URL; API pagination skipped: %s",
                response.url,
            )
            yield from self.parse_html_fallback(response)
            return

        yield self.make_api_request(
            category=category,
            category_url=response.url,
            page=0,
            depth=depth,
        )

    def make_api_request(self, category, category_url, page, depth):
        payload = {
            "storeContexts": [],
            "filterData": {
                "filter": {
                    "showAllDisplayVariants": False,
                    "showNotRangedProducts": False,
                    "productListSource": {
                        "displayCategory": {
                            "id": category["id"],
                            "level": category["level"],
                            "name": category["name"],
                        }
                    },
                    "paginationOptions": {
                        "page": page,
                        "pageSize": self.page_size,
                    },
                    "filterOptions": {
                        "dealsOnly": False,
                        "brandOptions": [],
                        "departmentOptions": [],
                        "serviceOptions": [],
                        "facetOptions": [],
                    },
                    "sortOptions": None,
                },
                "displayOptions": {"includeDisplayCategoryTree": True},
            },
            "forYouBonusBuyIds": [],
        }

        headers = {
            "Accept": "application/json, text/plain, */*",
            "Content-Type": "application/json",
            "Origin": "https://www.shoprite.co.za",
            "Referer": category_url,
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/130.0.0.0 Safari/537.36"
            ),
        }

        return JsonRequest(
            url=self.api_url,
            data=payload,
            headers=headers,
            callback=self.parse_api_page,
            errback=self.api_request_failed,
            meta={
                "category": category,
                "category_url": category_url,
                "page": page,
                "depth": depth,
                "handle_httpstatus_all": True,
            },
            dont_filter=True,
        )

    def parse_api_page(self, response):
        category = response.meta["category"]
        category_url = response.meta["category_url"]
        page = response.meta["page"]
        depth = response.meta.get("depth", 0)

        if response.status < 200 or response.status >= 300:
            self.logger.warning(
                "Shoprite API returned HTTP %s for category %s page %s",
                response.status, category_url, page,
            )
            yield scrapy.Request(
                category_url,
                callback=self.parse_html_fallback,
                errback=self.category_request_failed,
                meta={"fallback_only": True, "depth": depth},
                dont_filter=True,
            )
            return

        try:
            data = response.json()
        except (json.JSONDecodeError, ValueError):
            self.logger.warning("API response was not valid JSON for %s page %s", category_url, page)
            yield scrapy.Request(
                category_url,
                callback=self.parse_html_fallback,
                errback=self.category_request_failed,
                meta={"fallback_only": True, "depth": depth},
                dont_filter=True,
            )
            return

        products = self.find_products(data)
        total_count = self.find_total_count(data)

        if products is None:
            self.logger.warning("Could not find product list in API response: %s page %s", category_url, page)
            yield scrapy.Request(
                category_url,
                callback=self.parse_html_fallback,
                errback=self.category_request_failed,
                meta={"fallback_only": True, "depth": depth},
                dont_filter=True,
            )
            return

        emitted = 0
        duplicates = 0
        for product in products:
            if not isinstance(product, dict):
                continue
            item = self.map_api_product(product, category["name"], category_url)
            key = self.product_key(item.get("product_id"), item.get("article_number"))
            if key and key in self.seen_products:
                duplicates += 1
                continue
            if key:
                self.seen_products.add(key)
            emitted += 1
            yield item

        self.logger.info(
            "API category=%s page=%s returned=%s emitted=%s duplicates=%s totalCount=%s unique=%s",
            category_url, page, len(products), emitted, duplicates, total_count, len(self.seen_products),
        )

        # The captured endpoint response includes totalCount. Request every page
        # until the total has been covered. Stop defensively if the API returns
        # an empty page or omits totalCount to avoid an infinite loop.
        if products and total_count is not None and (page + 1) * self.page_size < total_count:
            yield self.make_api_request(category, category_url, page + 1, depth)
        elif not products and total_count and (page * self.page_size) < total_count:
            self.logger.warning(
                "API returned an empty page before totalCount was reached for %s page %s; stopping pagination",
                category_url, page,
            )

    @staticmethod
    def find_products(data):
        """Find the API's products array even if the response is nested."""
        if isinstance(data, dict):
            products = data.get("products")
            if isinstance(products, list):
                return products
            for value in data.values():
                result = ShopriteSpider.find_products(value)
                if result is not None:
                    return result
        elif isinstance(data, list):
            for value in data:
                result = ShopriteSpider.find_products(value)
                if result is not None:
                    return result
        return None

    @staticmethod
    def find_total_count(data):
        if isinstance(data, dict):
            value = data.get("totalCount")
            if isinstance(value, int):
                return value
            for child in data.values():
                result = ShopriteSpider.find_total_count(child)
                if result is not None:
                    return result
        elif isinstance(data, list):
            for child in data:
                result = ShopriteSpider.find_total_count(child)
                if result is not None:
                    return result
        return None

    @staticmethod
    def map_api_product(product, department_name, category_url):
        barcodes = product.get("barcodes")
        barcode = barcodes[0] if isinstance(barcodes, list) and barcodes else None
        return {
            "product_id": product.get("id"),
            "name": product.get("name"),
            "display_name": product.get("displayName"),
            "description": product.get("shortDescription"),
            "brand": product.get("brand"),
            "department": department_name,
            "source_url": category_url,
            "price": product.get("price"),
            "currency": product.get("currency") or "ZAR",
            "old_price": product.get("oldPrice"),
            "discounted_price": product.get("discountedPrice"),
            "is_on_promotion": product.get("isOnPromotion"),
            "in_stock": not product.get("outOfStock", True),
            "is_active": product.get("active"),
            "barcode": barcode,
            "article_number": product.get("articleNumber"),
            "image_url": product.get("imageURL"),
            "product_card_image_url": product.get("imageProductCardURL"),
            "service_option": product.get("serviceOptionId"),
            "fulfilment_pattern": product.get("fulfilmentPattern"),
            "attributes": product.get("attributes", []),
            "extraction_method": "shoprite_catalogue_api",
        }

    def parse_html_fallback(self, response):
        """Fallback only if the API fails; HTML may expose only a small subset."""
        count = 0
        for card in response.css("div[class*='product-card_card__']"):
            link = card.css('a[data-testid$="-product-card-link"]')
            if not link:
                link = card.css('a[href^="/product/"]')
            if not link:
                continue

            href = link.attrib.get("href", "")
            test_id = link.attrib.get("data-testid", "")
            product_id = test_id.removesuffix("-product-card-link") if test_id else None
            name = (
                link.attrib.get("aria-label")
                or link.attrib.get("title")
                or card.css("p[class*='product-card_product-name']::text").get()
            )

            price = None
            price_block = card.css("p[class*='price-display_price-text']")
            if price_block:
                full = price_block[0].css("span[class*='price-display_full']::text").get(default="").strip()
                half = price_block[0].css("span[class*='price-display_half']::text").get(default="").strip()
                if full:
                    price = f"{full}{half}"

            image_url = card.css("img::attr(src)").get() or card.css("img::attr(data-src)").get()
            if image_url and image_url.startswith("/"):
                image_url = "https://www.shoprite.co.za" + image_url
            promotion = card.css("[class*='promotion-badge_save']::text").get()

            key = self.product_key(product_id)
            if key and key in self.seen_products:
                continue
            if key:
                self.seen_products.add(key)

            count += 1
            yield {
                "product_id": product_id,
                "name": name.strip() if name else None,
                "display_name": None,
                "description": None,
                "brand": None,
                "department": None,
                "source_url": response.url,
                "price": price,
                "currency": "ZAR" if price else None,
                "old_price": None,
                "discounted_price": None,
                "is_on_promotion": bool(promotion),
                "in_stock": None,
                "is_active": None,
                "barcode": None,
                "article_number": None,
                "image_url": image_url,
                "product_card_image_url": image_url,
                "service_option": None,
                "fulfilment_pattern": None,
                "attributes": [],
                "extraction_method": "html_product_card_fallback",
            }

        self.logger.info("HTML fallback extracted %s cards from %s", count, response.url)

    def category_request_failed(self, failure):
        self.logger.warning("Category page request failed: %s", failure.request.url)

    def api_request_failed(self, failure):
        request = failure.request
        self.logger.warning(
            "Shoprite API request failed for %s page %s: %s",
            request.meta.get("category_url"), request.meta.get("page"), failure.value,
        )
        category_url = request.meta.get("category_url")
        if category_url:
            yield scrapy.Request(
                category_url,
                callback=self.parse_html_fallback,
                errback=self.category_request_failed,
                meta={"fallback_only": True, "depth": request.meta.get("depth", 0)},
                dont_filter=True,
            )

    @staticmethod
    def product_key(product_id=None, article_number=None):
        if product_id is not None:
            return str(product_id)
        if article_number is not None:
            return str(article_number)
        return None
