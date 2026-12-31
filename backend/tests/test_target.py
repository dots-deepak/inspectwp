import unittest

from app.core.target import TargetError, normalize_target


class NormalizeTargetTests(unittest.TestCase):
    def test_normalizes_public_url_and_redacts_query(self) -> None:
        target = normalize_target("HTTPS://Example.COM/a?q=private#section")

        self.assertEqual(target.host, "example.com")
        self.assertEqual(target.port, 443)
        self.assertEqual(target.request_target, "/a?q=private")
        self.assertEqual(target.redacted_url, "https://example.com/a")

    def test_encodes_path_spaces_and_rejects_ambiguous_empty_port(self) -> None:
        target = normalize_target("https://example.com/a b?q=c d")

        self.assertEqual(target.request_target, "/a%20b?q=c%20d")
        with self.assertRaises(TargetError):
            normalize_target("https://example.com:/")

    def test_rejects_malformed_or_unsupported_urls(self) -> None:
        for url in (
            "not a url",
            "ftp://example.com/",
            "https://user:password@example.com/",
            "https://example.com:444/",
            "http://example.com:443/",
            "http://localhost/",
            "http://127.0.0.1/",
            "http://[::ffff:127.0.0.1]/",
            "http://singlelabel/",
        ):
            with self.subTest(url=url), self.assertRaises(TargetError):
                normalize_target(url)

    def test_rejects_long_urls_and_invalid_ports(self) -> None:
        with self.assertRaises(TargetError):
            normalize_target("https://example.com/" + "a" * 2048)
        with self.assertRaises(TargetError):
            normalize_target("https://example.com:99999/")


if __name__ == "__main__":
    unittest.main()
