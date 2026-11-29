import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch


PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
try:
    import requests  # noqa: F401
except ImportError:
    # Only when the real package is missing: this suite sorts before
    # test_impersonation, which needs the real HTTPError.
    sys.modules["requests"] = types.SimpleNamespace(
        Session=lambda: object(), get=lambda *args, **kwargs: None,
        HTTPError=type("HTTPError", (Exception,), {}),
    )
import monitor  # noqa: E402


CFG = {
    "products_json_url": "https://flowgardens.com/products.json?limit=2",
    "allowed_types": [2],
    "new_listing_types": [2],
    "new_listing_exclude": ["clone", "seed", "cart", "cartridge", "disposable",
                            "vape", "pen", "510", "pre-roll", "preroll", "flowroll"],
    "new_listing_recheck_hours": 48,
}
NOW = datetime(2026, 11, 29, 17, 0, tzinfo=timezone.utc)


def iso(dt):
    return dt.isoformat()


def product(handle, title, tags=(), published=None, available=True,
            variants=None, product_type="", body=""):
    return {
        "handle": handle, "title": title, "tags": list(tags),
        "product_type": product_type, "body_html": body,
        "published_at": published or iso(NOW - timedelta(days=200)),
        "variants": variants or [{"title": "3.5g", "option1": "3.5g",
                                  "available": available}],
        "options": [],
    }


class FakeResp:
    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload


def fetch_with(pages, fail_on=()):
    """Run fetch() against canned products.json pages."""
    site = monitor.FlowGardensSmallsSite(CFG)

    def fake_get(session, url, ua, timeout, **kw):
        page = int(url.rsplit("page=", 1)[1])
        if page in fail_on:
            raise RuntimeError("HTTP 429 on page %d" % page)
        return FakeResp({"products": pages[page - 1] if page <= len(pages) else []})

    with patch.object(monitor, "http_get", side_effect=fake_get), \
            patch.object(monitor.time, "sleep"):
        return site, site.fetch(None, "ua", 10)


class TypesAndExclusions(unittest.TestCase):
    def setUp(self):
        self.site = monitor.FlowGardensSmallsSite(CFG)

    def test_types_come_from_tags_title_and_variants_not_description(self):
        self.assertEqual(self.site._types_of(product("a", "Banner Kush", ["Flower", "Type 2"])), [2])
        self.assertEqual(self.site._types_of(product("b", "THCa:CBD - Type 2 Sugar Leaf")), [2])
        multi = product("c", "Rosin Infused FlowRoll 2g", variants=[
            {"title": "Type 1", "available": True}, {"title": "Type 2", "available": True}])
        self.assertEqual(self.site._types_of(multi), [1, 2])
        pack = product("d", "Emerald Cup Winners Pack", body="Type 1, Type 2 and Type 3")
        self.assertEqual(self.site._types_of(pack), [])
        self.assertEqual(self.site._types_of(product("e", "Tier 2 Live Hash Rosin")), [])

    def test_exclusions(self):
        ex = self.site._excluded
        self.assertEqual(ex(product("a", "Type 2 Clones – Tang", ["Clones", "Type 2"])), "clones")
        self.assertEqual(ex(product("b", "Type 2 Seeds (THCa & CBD)", ["Seeds", "Type 2"])), "seeds")
        self.assertEqual(ex(product("c", "BHO Type 2 - THCa:CBD Live Resin Disposable Pen")), "disposable")
        self.assertEqual(ex(product("d", "BHO Type 2 - Live Resin Cartridge", ["Carts"])), "cartridge")
        self.assertEqual(ex(product("g", "Artisan Pre-Rolls (5-Pack)")), "pre-rolls")
        # The shop's tag alone is enough, whatever the title says.
        self.assertEqual(ex(product("k", "Pre-Packed Chillum", ["Pre-Rolls", "Type 2"])), "pre-rolls")
        self.assertEqual(ex(product("h", "Super Lemon MAC Pre-Roll")), "pre-roll")
        self.assertEqual(ex(product("i", "Preroll of The Month")), "preroll")
        self.assertEqual(ex(product("j", "FlowRoll 2g", ["Type 2"])), "flowroll")
        self.assertIsNone(ex(product("e", "Slightly Seeded Flower", ["Type 1"])))
        self.assertIsNone(ex(product("f", "Frosted Pines: Small Batch", ["Type 2"])))


class Fetch(unittest.TestCase):
    def test_reads_every_page_and_builds_catalog(self):
        pages = [[product("a", "A", ["Type 1"]), product("b", "B", ["Type 2"])],
                 [product("c", "Type 3 (CBD) Smallz", ["Type 3"])]]
        _, out = fetch_with(pages)
        self.assertEqual(sorted(out["catalog"]), ["a", "b", "c"])
        self.assertEqual(out["catalog"]["b"]["types"], [2])
        self.assertIn("type-3-cbd-smallz", list(out["products"]) + ["type-3-cbd-smallz"])
        self.assertEqual(list(out["products"]), ["c"])

    def test_page_two_failure_keeps_page_one(self):
        pages = [[product("a", "A"), product("b", "B")], [product("c", "C")]]
        _, out = fetch_with(pages, fail_on=(2,))
        self.assertEqual(sorted(out["catalog"]), ["a", "b"])

    def test_page_one_failure_and_empty_feed_raise(self):
        with self.assertRaises(RuntimeError):
            fetch_with([[product("a", "A")]], fail_on=(1,))
        with self.assertRaises(RuntimeError):
            fetch_with([[]])


class NewListings(unittest.TestCase):
    def setUp(self):
        self.site = monitor.FlowGardensSmallsSite(CFG)

    def run_diff(self, prev, catalog_products, now=NOW):
        catalog = {}
        for p in catalog_products:
            catalog[p["handle"]] = {
                "title": p["title"], "types": self.site._types_of(p),
                "published_at": p["published_at"],
                "available": any(v["available"] for v in p["variants"]),
                "excluded": self.site._excluded(p),
            }
        return self.site._diff_new_listings(prev, catalog, now=now)

    def seeded(self, products):
        records, since, alerts = self.run_diff({}, products, now=NOW - timedelta(days=1))
        self.assertEqual(alerts, [])
        return {"new_listings": records, "new_listings_since": since}

    def test_seed_is_silent_and_old_listings_never_fire(self):
        old = product("banner-kush", "Banner Kush", ["Type 2"])
        prev = self.seeded([old])
        _, _, alerts = self.run_diff(prev, [old])
        self.assertEqual(alerts, [])

    def test_new_type2_alerts_once(self):
        prev = self.seeded([])
        new = product("bordeaux-small-batch", "Bordeaux: Small Batch", ["Type 2"],
                      published=iso(NOW - timedelta(minutes=3)))
        records, since, alerts = self.run_diff(prev, [new])
        self.assertEqual([a["kind"] for a in alerts], ["NEW_LISTING"])
        self.assertIn("New Type 2 product; in stock", alerts[0]["details"])
        _, _, again = self.run_diff({"new_listings": records, "new_listings_since": since}, [new])
        self.assertEqual(again, [])

    def test_type1_and_excluded_are_silent(self):
        prev = self.seeded([])
        fresh = iso(NOW - timedelta(minutes=3))
        _, _, alerts = self.run_diff(prev, [
            product("runtz", "Runtz", ["Type 1"], published=fresh),
            product("t2-clone", "Type 2 Clones – Tang", ["Clones", "Type 2"], published=fresh),
            product("t2-pen", "BHO Type 2 Disposable Pen", published=fresh),
        ])
        self.assertEqual(alerts, [])

    def test_tag_added_later_alerts_inside_window_only(self):
        prev = self.seeded([])
        untagged = product("x", "Banana Mac", [], published=iso(NOW - timedelta(hours=2)))
        records, since, alerts = self.run_diff(prev, [untagged])
        self.assertEqual(alerts, [])
        tagged = dict(untagged, tags=["Type 2"])
        _, _, alerts = self.run_diff({"new_listings": records, "new_listings_since": since}, [tagged])
        self.assertEqual([a["kind"] for a in alerts], ["NEW_LISTING"])

        stale = product("y", "Royal Sherbet", ["Type 2"], published=iso(NOW - timedelta(hours=60)))
        prev2 = self.seeded([])
        prev2["new_listings_since"] = iso(NOW - timedelta(days=5))
        _, _, alerts = self.run_diff(prev2, [stale])
        self.assertEqual(alerts, [])

    def test_republished_product_alerts_as_relisted(self):
        old = product("tang", "Tang", ["Type 2"])
        prev = self.seeded([old])
        back = dict(old, published_at=iso(NOW - timedelta(minutes=5)))
        _, _, alerts = self.run_diff(prev, [back])
        self.assertEqual(len(alerts), 1)
        self.assertTrue(alerts[0]["details"].startswith("Relisted Type 2"))

    def test_listed_sold_out_then_in_stock_follow_up_once(self):
        prev = self.seeded([])
        so = product("flows-cookies", "Flows Cookies: Small Batch", ["Type 2"],
                     published=iso(NOW - timedelta(minutes=3)), available=False)
        records, since, alerts = self.run_diff(prev, [so])
        self.assertIn("listed sold out", alerts[0]["details"])
        state = {"new_listings": records, "new_listings_since": since}
        live = dict(so, variants=[{"title": "3.5g", "available": True}])
        records, since, alerts = self.run_diff(state, [live], now=NOW + timedelta(hours=1))
        self.assertEqual([a["kind"] for a in alerts], ["IN_STOCK"])
        state = {"new_listings": records, "new_listings_since": since}
        _, _, alerts = self.run_diff(state, [live], now=NOW + timedelta(hours=2))
        self.assertEqual(alerts, [])

    def test_new_type2_smallz_alerts_once_not_twice(self):
        pages = [[product("runtz", "Runtz", ["Type 1"])]]
        _, first = fetch_with(pages)
        site = monitor.FlowGardensSmallsSite(CFG)
        state, alerts = site.diff({"products": {}}, first)
        self.assertEqual(alerts, [])
        smallz = product("type-2-smallz", "Type 2 (THCa:CBD) Smallz", ["Type 2"],
                         published=iso(datetime.now(timezone.utc) - timedelta(minutes=2)))
        _, second = fetch_with([[smallz, product("runtz", "Runtz", ["Type 1"])]])
        _, alerts = site.diff(state, second)
        self.assertEqual([a["kind"] for a in alerts], ["NEW_PRODUCT"])


if __name__ == "__main__":
    unittest.main()
