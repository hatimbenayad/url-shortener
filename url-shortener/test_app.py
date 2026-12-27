import json
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

from app import URLStore, make_handler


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


class ShortenerHandlerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        store = URLStore(Path(self.tmp.name) / "test.db")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.tmp.cleanup()

    def test_shorten_rejects_non_object_json(self) -> None:
        for body in ("[]", "null"):
            with self.subTest(body=body):
                connection = HTTPConnection("127.0.0.1", self.server.server_port)
                try:
                    connection.request(
                        "POST",
                        "/shorten",
                        body=body,
                        headers={"Content-Type": "application/json"},
                    )
                    response = connection.getresponse()
                    payload = json.loads(response.read())
                finally:
                    connection.close()

                self.assertEqual(response.status, 400)
                self.assertEqual(
                    payload["error"], "Request body must be a JSON object."
                )


if __name__ == "__main__":
    unittest.main()
