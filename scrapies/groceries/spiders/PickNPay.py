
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

    category_url = (
        "https://www.pnp.co.za/c/pnpbase"
        "?sortCode=price-asc&currentPage=0"
    )

    page_size = 72
    store_code = "WC21"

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
        "FEED_EXPORT_ENCODING": "utf-8",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.seen_products = set()

    async def start(self):
        self.logger.info("Starting Pick n Pay API scraper")
        yield self.build_request(0)

    def build_request(self, page_number):
        params = {
            "fields": self.fields,
            "query": ":price-asc:allCategories:pnpbase",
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
                "Origin": "https://www.pnp.co.za",
                "Referer": self.category_url,
            },
            callback=self.parse,
            errback=self.handle_error,
            meta={"page_number": page_number},
        )

    def parse(self, response):
        page_number = response.meta["page_number"]

        self.logger.info(
            "Received page %s | HTTP %s",
            page_number,
            response.status,
        )

        try:
            data = json.loads(response.text)
        except json.JSONDecodeError:
            self.logger.error(
                "Page %s did not return valid JSON. Preview: %s",
                page_number,
                response.text[:500],
            )
            return

        products = data.get("products", [])
        pagination = data.get("pagination", {})

        current_page = pagination.get("currentPage", page_number)
        total_pages = pagination.get("totalPages", 0)
        total_results = pagination.get("totalResults", 0)

        self.logger.info(
            "Page %s/%s | Products returned: %s | "
            "Reported total results: %s",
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
                    "Skipping product without a product code"
                )
                continue

            if product_code in self.seen_products:
                continue

            self.seen_products.add(product_code)

            price = product.get("price", {})
            stock = product.get("stock", {})

            images = [
                image.get("url")
                for image in product.get("images", [])
                if image.get("url")
            ]

            yield {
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
                "number_of_reviews": product.get("numberOfReviews"),
                "categories": product.get("categoryNames", []),
                "images": images,
                "source_page": current_page,
            }

        # Request the next page until the API's final page.
        if total_pages and current_page + 1 < total_pages:
            yield self.build_request(current_page + 1)
        else:
            self.logger.info(
                "Pagination complete. Unique products collected: %s",
                len(self.seen_products),
            )

    def handle_error(self, failure):
        self.logger.error(
            "Request failed for %s: %s",
            failure.request.url,
            failure.value,
        )
