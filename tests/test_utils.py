import unittest

from src.utils import TTLCache, split_text, strip_html


class SplitTextTest(unittest.TestCase):
    def test_short_text_is_not_split(self):
        self.assertEqual(split_text("привет", limit=10), ["привет"])

    def test_splits_on_line_boundaries(self):
        parts = split_text("a" * 10 + "\n" + "b" * 10, limit=12)

        self.assertEqual(parts, ["a" * 10, "b" * 10])

    def test_long_line_is_cut_into_pieces(self):
        parts = split_text("c" * 25, limit=10)

        self.assertEqual(parts, ["c" * 10, "c" * 10, "c" * 5])
        self.assertTrue(all(len(part) <= 10 for part in parts))


class StripHtmlTest(unittest.TestCase):
    def test_removes_tags_and_unescapes(self):
        self.assertEqual(strip_html("<b>Привет</b> &amp; мир"), "Привет & мир")


class TTLCacheTest(unittest.TestCase):
    def test_get_set_and_default(self):
        cache = TTLCache(maxsize=10, ttl_seconds=60)
        cache.set("key", 1)

        self.assertEqual(cache.get("key"), 1)
        self.assertIsNone(cache.get("missing"))
        self.assertEqual(cache.get("missing", "fallback"), "fallback")

    def test_oldest_entry_is_evicted(self):
        cache = TTLCache(maxsize=2, ttl_seconds=60)
        cache.set("a", 1)
        cache.set("b", 2)
        cache.set("c", 3)

        self.assertIsNone(cache.get("a"))
        self.assertEqual(cache.get("c"), 3)

    def test_pop_removes_entry(self):
        cache = TTLCache(maxsize=10, ttl_seconds=60)
        cache.set("key", 1)

        self.assertEqual(cache.pop("key"), 1)
        self.assertIsNone(cache.get("key"))


if __name__ == '__main__':
    unittest.main()
