
import scrapy
from urllib.parse import urlencode


class TakealotApiSpider(scrapy.Spider):
    name = "takealot_api"
    allowed_domains = ["api.takealot.com"]

    api_url = (
        "https://api.takealot.com/rest/v-1-19-0/"
        "searches/products,filters,facets,sort_options,breadcrumbs,"
        "slots_audience,context,seo,layout,related_searches,suggested_filters"
    )

    base_params = {
        "sort": "Relevance",
        "department_slug": "household-food-beverages",
        "category_slug": "groceries-31737",
        "location_id": "53524393",
    }

    custom_settings = {
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "DOWNLOAD_DELAY": 1,
        "FEED_EXPORT_ENCODING": "utf-8",
    }

    async def start(self):
        yield self.make_request()

    def make_request(self, cursor=None):
        params = self.base_params.copy()

        if cursor:
            params["after"] = cursor

        url = f"{self.api_url}?{urlencode(params)}"

        return scrapy.Request(
            url=url,
            callback=self.parse,
            headers={"Accept": "application/json"},
            errback=self.request_failed,
            meta={"cursor": cursor},
        )

    def parse(self, response):
        try:
            data = response.json()
        except ValueError:
            self.logger.error("Invalid JSON response: %s", response.text[:500])
            return

        products_section = (
            data.get("sections", {}).get("products", {})
        )
        results = products_section.get("results", [])
        paging = products_section.get("paging", {})

        current_cursor = response.meta.get("cursor")
        self.logger.info(
            "Page cursor=%s; products=%d",
            current_cursor or "FIRST",
            len(results),
        )

        for result in results:
            product = result.get("product_views", {})
            if not product:
                continue

            core = product.get("core", {})
            buybox = product.get("buybox_summary", {})
            stock = product.get("stock_availability_summary", {})
            reviews = product.get("review_summary", {})
            gallery = product.get("gallery", {})

            delivery = stock.get("estimated_delivery") or {}
            if not isinstance(delivery, dict):
                delivery = {}

            yield {
                "product_id": core.get("id"),
                "title": core.get("title"),
                "slug": core.get("slug"),
                "subtitle": core.get("subtitle"),
                "brand": core.get("brand"),
                "price": (buybox.get("prices") or [None])[0],
                "display_price": buybox.get("pretty_price"),
                "original_price": buybox.get("listing_price"),
                "discount": buybox.get("saving"),
                "currency": "ZAR",
                "rating": reviews.get(
                    "star_rating", core.get("star_rating")
                ),
                "review_count": reviews.get(
                    "review_count", core.get("reviews")
                ),
                "rating_distribution": reviews.get("distribution", {}),
                "in_stock": stock.get("is_in_stock"),
                "stock_status": stock.get("status"),
                "is_imported": stock.get("is_imported"),
                "distribution_centres": [
                    centre.get("text")
                    for centre in stock.get("distribution_centres", [])
                ],
                "estimated_delivery": delivery.get("estimated_dates"),
                "image_urls": gallery.get("images", []),
                "image_count": gallery.get("count", 0),
                "badges": [
                    badge.get("value")
                    for badge in product.get("badges", {}).get("entries", [])
                ],
                "product_listing_id": buybox.get("product_id"),
                "tsin": buybox.get("tsin"),
                "add_to_cart_available": buybox.get(
                    "is_add_to_cart_available"
                ),
            }

        next_cursor = paging.get("next_is_after")

        if next_cursor:
            if next_cursor == current_cursor:
                self.logger.warning(
                    "Pagination cursor did not change; stopping to avoid a loop."
                )
                return

            yield self.make_request(next_cursor)
        else:
            self.logger.info("No next cursor. Pagination complete.")

    def request_failed(self, failure):
        self.logger.error("Takealot request failed: %s", failure)
