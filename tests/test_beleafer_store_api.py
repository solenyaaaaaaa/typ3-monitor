"""Beleafer reads the WooCommerce Store API first, the category page second.

Regression for 2026-12-03 (issue #11): from 16:32 UTC the GitHub runner got
the indoor category page with no product links in it (SiteGround bot check),
"no products parsed" on every poll, 6 h dark. The Store API carried the same
33 products and the same Type text.
"""
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))


class _HTTPError(Exception):
    def __init__(self, *args, response=None):
        super().__init__(*args)
        self.response = response


# Same requests stub as the other tests: only the import-time surface. This
# file sorts first, so its stub is the one later test files see; HTTPError
# must take `response=` like the real one (test_impersonation relies on it).
if "requests" not in sys.modules:
    sys.modules["requests"] = types.SimpleNamespace(
        Session=lambda: object(), get=lambda *args, **kwargs: None,
        HTTPError=_HTTPError,
    )
import monitor  # noqa: E402

CATEGORY = "https://beleafer.com/product-category/hemp-flower/indoor/"
API = "https://beleafer.com/wp-json/wc/store/v1/products"
P1 = "https://beleafer.com/product/emo-indoor/"
P2 = "https://beleafer.com/product/garlic-gooey-indoor/"
API_JSON = [
    {"permalink": P1, "short_description": "<p>Dense nugs. <strong>Type 2</strong></p>"},
    {"permalink": P2, "short_description": "<p>Type 3 gas.</p>"},
    # Anything that is not a product URL is ignored, as in the HTML parse.
    {"permalink": "https://beleafer.com/?p=1", "short_description": "Type 2"},
]
LISTING = '<a href="%s">Emo</a><a href="%s">Garlic</a>' % (P1, P2)
CHALLENGE = "<html><title>One moment, please...</title>verifying</html>"


class Resp:
    def __init__(self, text="", data=None):
        self.text = text
        self._data = data

    def json(self):
        return self._data


def site(**extra):
    cfg = {"enabled": True, "category_url": CATEGORY, "allowed_types": [2],
           "impersonate": True, "products_api_url": API,
           "api_category": "indoor"}
    cfg.update(extra)
    return monitor.BeleaferIndoorSite(cfg)


class BeleaferStoreApiTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(monitor.time, "sleep")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_api_listing_matches_page_listing_while_page_is_challenged(self):
        calls = []

        def fake(session, url, ua, timeout, **kw):
            calls.append(url)
            if url.startswith(API):
                return Resp(data=API_JSON)
            return Resp(text=CHALLENGE)  # the bot check, under a 200

        s = site()
        with patch.object(monitor, "http_get", side_effect=fake):
            out = s.fetch(None, "ua", 5)
        self.assertEqual(out, {"product_urls": sorted([P1, P2])})
        self.assertTrue(calls[0].startswith(API + "?category=indoor"))
        self.assertFalse(any(c.startswith(CATEGORY) for c in calls))

    def test_type_comes_from_api_summary_without_fetching_the_page(self):
        def fake(session, url, ua, timeout, **kw):
            if url.startswith(API):
                return Resp(data=API_JSON)
            raise AssertionError("product page fetched: %s" % url)

        s = site()
        with patch.object(monitor, "http_get", side_effect=fake):
            s.fetch(None, "ua", 5)
            matched, record, alert = s._evaluate(P1)
            self.assertTrue(matched)
            self.assertEqual(record["types"], [2])
            matched, record, _ = s._evaluate(P2)
            self.assertFalse(matched)
            self.assertEqual(record["types"], [3])

    def test_falls_back_to_category_page_when_api_fails(self):
        def fake(session, url, ua, timeout, **kw):
            if url.startswith(API):
                raise RuntimeError("403")
            if url == CATEGORY:
                return Resp(text=LISTING)
            return Resp(text="")  # page 2: nothing new ends pagination

        with patch.object(monitor, "http_get", side_effect=fake):
            out = site().fetch(None, "ua", 5)
        self.assertEqual(out, {"product_urls": sorted([P1, P2])})

    def test_both_paths_failing_raises_naming_both(self):
        def fake(session, url, ua, timeout, **kw):
            if url.startswith(API):
                return Resp(data=[])  # zero products is never a real catalog
            return Resp(text=CHALLENGE)

        with patch.object(monitor, "http_get", side_effect=fake):
            with self.assertRaises(RuntimeError) as ctx:
                site().fetch(None, "ua", 5)
        msg = str(ctx.exception)
        self.assertIn("Store API", msg)
        self.assertIn("no products parsed", msg)

    def test_non_json_api_answer_names_the_page(self):
        class HtmlResp(Resp):
            status_code = 200

            def json(self):
                raise ValueError("Expecting value: line 1 column 1 (char 0)")

        def fake(session, url, ua, timeout, **kw):
            if url.startswith(API):
                return HtmlResp(text=CHALLENGE)
            return Resp(text=CHALLENGE)

        with patch.object(monitor, "http_get", side_effect=fake):
            with self.assertRaises(RuntimeError) as ctx:
                site().fetch(None, "ua", 5)
        msg = str(ctx.exception)
        self.assertIn("non-JSON", msg)
        self.assertIn("One moment, please...", msg)
        self.assertIn("no products parsed", msg)

    def test_without_api_config_uses_category_page_only(self):
        def fake(session, url, ua, timeout, **kw):
            if url.startswith(API):
                raise AssertionError("API used without config")
            return Resp(text=LISTING if url == CATEGORY else "")

        with patch.object(monitor, "http_get", side_effect=fake):
            out = site(products_api_url=None).fetch(None, "ua", 5)
        self.assertEqual(out, {"product_urls": sorted([P1, P2])})


if __name__ == "__main__":
    unittest.main()
