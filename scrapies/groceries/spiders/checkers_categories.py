from pathlib import Path

import scrapy
from scrapy.spidermiddlewares.httperror import HttpError
from twisted.internet.error import DNSLookupError, TimeoutError, TCPTimedOutError


class CheckersCategoriesSpider(scrapy.Spider):
    name = "checkers_categories"

    custom_settings = {
        # Keep the first run gentle while checking how the site responds.
        "ROBOTSTXT_OBEY": True,
        "DOWNLOAD_DELAY": 1.0,
        "CONCURRENT_REQUESTS": 2,
        "AUTOTHROTTLE_ENABLED": True,
        "AUTOTHROTTLE_START_DELAY": 1.0,
        "AUTOTHROTTLE_MAX_DELAY": 10.0,
        "RETRY_TIMES": 2,
        "FEEDS": {
            "checkers_category_report.json": {
                "format": "json",
                "encoding": "utf8",
                "indent": 2,
                "overwrite": True,
            }
        },
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        project_root = Path(__file__).resolve().parents[2]
        urls_file = project_root / "category_urls.txt"

        if not urls_file.exists():
            raise FileNotFoundError(f"Could not find {urls_file}. Put category_urls.txt in the same directory as scrapy.cfg.")

        # Keep order while removing duplicates and blank lines.
        self.category_urls = list(
            dict.fromkeys(
                line.strip()
                for line in urls_file.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.strip().startswith("#")
            )
        )

    async def start(self):
        self.logger.info("Loaded %d category URLs", len(self.category_urls))
        for url in self.category_urls:
            yield scrapy.Request(
                url=url,
                callback=self.parse_category,
                errback=self.request_failed,
                meta={"handle_httpstatus_all": True},
            )

    def parse_category(self, response):
        title = response.css("title::text").get()
        content_type = response.headers.get("Content-Type", b"").decode(
            "latin-1", errors="replace"
        )

        yield {
            "requested_url": response.request.url,
            "final_url": response.url,
            "http_status": response.status,
            "page_title": title.strip() if title else None,
            "content_type": content_type,
            "response_bytes": len(response.body),
            "result": (
                "ok" if 200 <= response.status < 300
                else "http_error"
            ),
        }

        if response.status >= 400:
            self.logger.warning(
                "HTTP %s for %s", response.status, response.url
            )

    def request_failed(self, failure):
        request = failure.request
        error = failure.value

        yield {
            "requested_url": request.url,
            "final_url": None,
            "http_status": None,
            "page_title": None,
            "content_type": None,
            "response_bytes": 0,
            "result": "request_failed",
            "error_type": error.__class__.__name__,
            "error": str(error),
        }

        self.logger.warning("Request failed for %s: %s", request.url, error)
