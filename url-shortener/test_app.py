import tempfile
import unittest
from pathlib import Path

from app import URLStore


class URLStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = URLStore(Path(self.tmp.name) / "test.db")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_shorten_and_resolve(self) -> None:
        code = self.store.shorten("https://github.com/hatimbenayad/soctra")
        self.assertEqual(len(code), 6)
        self.assertEqual(self.store.resolve(code), "https://github.com/hatimbenayad/soctra")
        recent = self.store.list_recent()
        self.assertEqual(recent[0]["clicks"], 1)

    def test_same_url_reuses_code(self) -> None:
        c1 = self.store.shorten("https://example.com/docs")
        c2 = self.store.shorten("https://example.com/docs")
        self.assertEqual(c1, c2)

    def test_rejects_invalid_url(self) -> None:
        with self.assertRaises(ValueError):
            self.store.shorten("ftp://example.com")
        with self.assertRaises(ValueError):
            self.store.shorten("not-a-url")

    def test_missing_code_returns_none(self) -> None:
        self.assertIsNone(self.store.resolve("nope99"))

    def test_custom_alias(self) -> None:
        code = self.store.shorten("https://example.com/guide", alias="my-guide")
        self.assertEqual(code, "my-guide")
        self.assertEqual(self.store.resolve("my-guide"), "https://example.com/guide")
        with self.assertRaises(ValueError):
            self.store.shorten("https://example.com/other", alias="my-guide")
        with self.assertRaises(ValueError):
            self.store.shorten("https://example.com/other", alias="api")


if __name__ == "__main__":
    unittest.main()
