import json
import scrapy

from urllib.parse import urlencode


class PickNPaySpider(scrapy.Spider):
    name = "picknpay"
    allowed_domains = ["pnp.co.za"]

    api_url = (
        "https://www.pnp.co.za/"
        "pnphybris/v2/pnp-spa/products/search"
    )

    base_url = "https://www.pnp.co.za"
    root_category = "pnpbase"
    category_suffix = "-423144840"

    page_size = 72
    store_code = "WC21"

    # Category names and URL slugs.
    # Food Cupboard is confirmed; verify the remaining slugs
    # against the actual Pick n Pay category URLs.
    categories = [
        ("Food Cupboard", "food-cupboard"),
        ("Personal Care & Hygiene", "personal-care-and-hygiene"),
        ("Liquor Store", "liquor-store"),
        ("Chocolates, Chips & Snacks", "chocolates-chips-and-snacks"),
        ("Beverages", "beverages"),
        ("Household & Cleaning", "household-and-cleaning"),
        ("Home & Appliances", "home-and-appliances"),
        ("Health & Wellness", "health-and-wellness"),
        ("Outdoor & DIY", "outdoor-and-diy"),
        ("Milk, Dairy & Eggs", "milk-dairy-and-eggs"),
        ("Stationery", "stationery"),
        ("Frozen Food", "frozen-food"),
        ("Pet Care", "pet-care"),
        ("Baby", "baby"),
        ("Coffee, Tea & Hot Drinks", "coffee-tea-and-hot-drinks"),
        ("Fresh Fruit & Vegetables", "fresh-fruit-and-vegetables"),
        ("Bakery", "bakery"),
        ("Toys & Games", "toys-and-games"),
        ("Deli & Party", "deli-and-party"),
        ("Ready Meals & Desserts", "ready-meals-and-desserts"),
        ("Fresh Meat, Poultry & Seafood", "fresh-meat-poultry-and-seafood"),
        ("Electronics & Office", "electronics-and-office"),
        ("Flowers & Plants", "flowers-and-plants"),
        ("Office Equipment", "office-equipment"),
    ]

    fields = (
        "products("
        "variantMatrix(FULL),"
        "productIdForTracking,"
        "sponsoredProduct,"
        "onlineSalesAdId,"
        "onlineSalesExtendedAdId,"
        "code,"
        "name,"
        "brandSellerId,"
        "averageWeight,"
        "summary,"
        "price(FULL),"
        "images(DEFAULT),"
        "stock(FULL),"
        "averageRating,"
        "numberOfReviews,"
        "variantOptions,"
        "maxOrderQuantity,"
        "productDisplayBadges(DEFAULT),"
        "allowedQuantities(DEFAULT),"
        "available,"
        "quantityType,"
        "defaultQuantityOfUom,"
        "inStockIndicator,"
        "defaultUnitOfMeasure,"
        "potentialPromotions(FULL),"
        "categoryNames"
        "),"
        "facets,"
        "breadcrumbs,"
        "pagination(DEFAULT),"
        "sorts(DEFAULT),"
        "freeTextSearch,"
        "currentQuery,"
        "responseJson,"
        "seoCategoryContent,"
        "seoCategoryTitle,"
        "refinedContent,"
        "categoryDescription,"
        "keywordRedirectUrl"
    )

    custom_settings = {
        "DOWNLOAD_DELAY": 1,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 2,
        "RETRY_ENABLED": True,
        "RETRY_TIMES": 3,
        "FEED_EXPORT_ENCODING": "utf-8",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.seen_products = set()

        self.category_stats = {
            slug: {
                "name": name,
                "pages": 0,
                "products_returned": 0,
                "new_products": 0,
                "errors": 0,
            }
            for name, slug in self.categories
        }

    async def start(self):
        self.logger.info(
            "Starting Pick n Pay scraper for %s categories",
            len(self.categories),
        )

        for category_name, category_slug in self.categories:
            yield self.build_request(
                category_name=category_name,
                category_slug=category_slug,
                page_number=0,
            )

    def build_request(
        self,
        category_name,
        category_slug,
        page_number,
    ):
        # Example:
        # :price-asc:allCategories:pnpbase:
        # category:food-cupboard-423144840
        category_identifier = (
            f"{category_slug}{self.category_suffix}"
        )

        category_query = (
            f":price-asc:allCategories:{self.root_category}"
            f":category:{category_identifier}"
        )

        # Build the category page URL for the Referer header.
        referer_params = {
            "query": category_query,
            "currentPage": page_number,
        }

        referer_url = (
            f"{self.base_url}/c/{self.root_category}?"
            f"{urlencode(referer_params)}"
        )

        # Build the API request.
        params = {
            "fields": self.fields,
            "query": category_query,
            "pageSize": self.page_size,
            "currentPage": page_number,
            "sort": "price-asc",
            "storeCode": self.store_code,
            "lang": "en",
            "curr": "ZAR",
        }

        url = f"{self.api_url}?{urlencode(params)}"

        return scrapy.Request(
            url=url,
            method="POST",
            headers={
                "Accept": "application/json",
                "Origin": self.base_url,
                "Referer": referer_url,
            },
            callback=self.parse,
            errback=self.handle_error,
            meta={
                "category_name": category_name,
                "category_slug": category_slug,
                "page_number": page_number,
            },
        )

    def parse(self, response):
        category_name = response.meta["category_name"]
        category_slug = response.meta["category_slug"]
        requested_page = response.meta["page_number"]

        stats = self.category_stats[category_slug]

        self.logger.info(
            "Category: %s | Page: %s | HTTP: %s",
            category_name,
            requested_page + 1,
            response.status,
        )

        try:
            data = json.loads(response.text)
        except json.JSONDecodeError:
            stats["errors"] += 1

            self.logger.error(
                "Invalid JSON | Category: %s | Page: %s | "
                "Response: %s",
                category_name,
                requested_page + 1,
                response.text[:500],
            )
            return

        products = data.get("products", [])
        pagination = data.get("pagination", {})

        current_page = pagination.get(
            "currentPage",
            requested_page,
        )

        total_pages = pagination.get("totalPages", 0)
        total_results = pagination.get("totalResults", 0)

        stats["pages"] += 1
        stats["products_returned"] += len(products)

        self.logger.info(
            "%s | Page %s/%s | Returned: %s | "
            "Reported total: %s",
            category_name,
            current_page + 1,
            total_pages,
            len(products),
            total_results,
        )

        for product in products:
            product_code = (
                product.get("code")
                or product.get("productIdForTracking")
            )

            if not product_code:
                self.logger.warning(
                    "Skipping product without code: %s",
                    product.get("name"),
                )
                continue

            if product_code in self.seen_products:
                continue

            self.seen_products.add(product_code)
            stats["new_products"] += 1

            price = product.get("price") or {}
            stock = product.get("stock") or {}

            images = [
                image.get("url")
                for image in product.get("images", [])
                if image.get("url")
            ]

            yield {
                "source": "picknpay",
                "product_code": product_code,
                "name": product.get("name"),
                "brand": product.get("brandSellerId"),
                "price": price.get("value"),
                "formatted_price": price.get("formattedValue"),
                "old_price": price.get("oldPrice"),
                "currency": price.get("currencyIso", "ZAR"),
                "available": product.get("available"),
                "in_stock": product.get("inStockIndicator"),
                "stock_status": stock.get("stockLevelStatus"),
                "average_rating": product.get("averageRating"),
                "number_of_reviews": product.get(
                    "numberOfReviews"
                ),
                "categories": product.get("categoryNames", []),
                "scraped_category": category_name,
                "images": images,
                "source_page": current_page,
            }

        # Request the next page for this category.
        if total_pages and current_page + 1 < total_pages:
            yield self.build_request(
                category_name=category_name,
                category_slug=category_slug,
                page_number=current_page + 1,
            )
        else:
            self.logger.info(
                "Completed category: %s | Pages: %s | "
                "New unique products: %s",
                category_name,
                stats["pages"],
                stats["new_products"],
            )

    def handle_error(self, failure):
        request = failure.request

        category_name = request.meta.get(
            "category_name",
            "Unknown",
        )

        category_slug = request.meta.get("category_slug")
        page_number = request.meta.get("page_number", 0)

        if category_slug in self.category_stats:
            self.category_stats[category_slug]["errors"] += 1

        self.logger.error(
            "Request failed | Category: %s | Page: %s | "
            "Error: %s",
            category_name,
            page_number + 1,
            failure.value,
        )

        if failure.check(scrapy.spidermiddlewares.httperror.HttpError):
            response = failure.value.response

            self.logger.error(
                "HTTP %s | URL: %s | Response: %s",
                response.status,
                response.url,
                response.text[:500],
            )

    def closed(self, reason):
        self.logger.info("=" * 65)
        self.logger.info("PICK N PAY SCRAPING SUMMARY")
        self.logger.info("Close reason: %s", reason)
        self.logger.info(
            "Total unique products: %s",
            len(self.seen_products),
        )

        for stats in self.category_stats.values():
            self.logger.info(
                "%s | Pages: %s | Returned: %s | "
                "New unique: %s | Errors: %s",
                stats["name"],
                stats["pages"],
                stats["products_returned"],
                stats["new_products"],
                stats["errors"],
            )

        self.logger.info("=" * 65)
