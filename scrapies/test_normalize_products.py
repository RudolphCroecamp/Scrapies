#!/usr/bin/env python3
"""
Unit Test Suite for Product Normalisation Pipeline
--------------------------------------------------
Runs assertions against the four South African retailer sample records and edge cases.
"""

import unittest
from normalize_products import Normaliser, detect_source_from_filename

class TestProductNormalisation(unittest.TestCase):

    def setUp(self):
        self.takealot_sample = {
            "product_id": 70902784,
            "tsin": "89452311",
            "title": "Nescafé Gold Instant Coffee 200g",
            "subtitle": "Rich & Smooth",
            "brand": "Nescafé",
            "price": 149.00,
            "original_price": 179.00,
            "currency": "ZAR",
            "rating": 4.8,
            "review_count": 120,
            "in_stock": True,
            "stock_status": "In Stock",
            "on_sale": True,
            "image_urls": ["https://media.takealot.com/covers_tsins/89452311/89452311-1-pdpx.jpg"],
            "distribution_centres": ["CPT_DC", "JHB_DC"],
            "estimated_delivery": "1-2 days"
        }

        self.woolworths_sample = {
            "product_id": "6920354827952",
            "name": "Organic Medium Roast Coffee Beans 500g",
            "description": "100% Arabica beans sourced sustainably.",
            "brand": "Woolworths",
            "price": 129.99,
            "currency": "ZAR",
            "rating": 4.5,
            "review_count": 34,
            "on_sale": False,
            "in_stock": True,
            "image_url": "https://img.woolworths.co.za/Images/ProductImages/6920354827952.jpg",
            "categories": ["Food", "Pantry", "Coffee"],
            "product_url": "https://www.woolworths.co.za/prod/6920354827952"
        }

        self.checkers_sample = {
            "product_id": "67a609755d2231e3ba204c5b",
            "barcode": "6001007011002",
            "name": "Housebrand Fresh Milk 2L",
            "brand": "Housebrand",
            "department": "Fresh Milk & Cream",
            "price": 42.99,
            "old_price": 4299,  # Cents vs Rands Anomaly
            "is_on_promotion": True,
            "in_stock": True,
            "image_url": "https://www.checkers.co.za/medias/42.jpg",
            "attributes": [
                {"name": "Volume", "value": "2L"},
                {"name": "Fat Content", "value": "Full Cream"}
            ],
            "source_url": "https://www.checkers.co.za/c-2256/All-Departments" # Department URL
        }

        self.picknpay_sample = {
            "product_code": "000000000000256562_EA",
            "name": "PnP White Sugar 2kg",
            "brand": "PnP",
            "price": 49.99,
            "old_price": 0,  # Invalid old_price
            "currency": "ZAR",
            "available": True,
            "stock_status": "AVAILABLE",
            "average_rating": 4.2,
            "number_of_reviews": 15,
            "categories": ["Pantry", "Sugar & Sweeteners"]
        }

    def test_takealot_mapping(self):
        norm, errors = Normaliser.normalise(self.takealot_sample, "takealot", "takealot.json")
        self.assertEqual(errors, [])
        self.assertEqual(norm["record_id"], "takealot-70902784")
        self.assertEqual(norm["source_item_id"], "70902784")
        self.assertEqual(norm["price"], 149.00)
        self.assertEqual(norm["original_price"], 179.00)
        self.assertEqual(norm["discount_percentage"], 16.76)
        self.assertTrue(norm["on_sale"])
        self.assertEqual(norm["store_ids"], ["CPT_DC", "JHB_DC"])

    def test_woolworths_mapping(self):
        norm, errors = Normaliser.normalise(self.woolworths_sample, "woolworths", "woolworths.json")
        self.assertEqual(errors, [])
        self.assertEqual(norm["record_id"], "woolworths-6920354827952")
        self.assertEqual(norm["category"], "Food > Pantry > Coffee")
        self.assertEqual(norm["image_urls"], ["https://img.woolworths.co.za/Images/ProductImages/6920354827952.jpg"])

    def test_checkers_anomaly_guard(self):
        norm, errors = Normaliser.normalise(self.checkers_sample, "checkers", "checkers.json")
        self.assertEqual(errors, [])
        # Price anomaly test: 4299 converted to 42.99 -> no discount because orig_price <= price
        self.assertEqual(norm["price"], 42.99)
        self.assertIsNone(norm["original_price"])
        self.assertEqual(norm["attributes"]["Volume"], "2L")
        # URL Check: source_url was category, so product_url should be None
        self.assertIsNone(norm["product_url"])

    def test_picknpay_leading_zeros(self):
        norm, errors = Normaliser.normalise(self.picknpay_sample, "picknpay", "picknpay.json")
        self.assertEqual(errors, [])
        self.assertEqual(norm["record_id"], "picknpay-000000000000256562_EA")
        self.assertEqual(norm["source_item_id"], "000000000000256562_EA")
        self.assertIsNone(norm["original_price"]) # Zero old_price ignored

    def test_source_detection(self):
        self.assertEqual(detect_source_from_filename("/path/to/takealot_products.jsonl"), "takealot")
        self.assertEqual(detect_source_from_filename("pnp_scraped.json"), "picknpay")

if __name__ == "__main__":
    unittest.main()