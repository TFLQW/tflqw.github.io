import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "scholar", Path(__file__).with_name("update_scholar_citations.py")
)
scholar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scholar)


class RefreshTests(unittest.TestCase):
    def response(self, articles, next_url=None):
        data = {"search_metadata": {"status": "Success"}, "articles": articles}
        if next_url:
            data["serpapi_pagination"] = {"next": next_url}
        return io.BytesIO(json.dumps(data).encode())

    def test_missing_key_is_failure_before_network_or_writes(self):
        with patch.dict(scholar.os.environ, {"SERPAPI_API_KEY": ""}), patch.object(
            scholar.urllib.request, "urlopen"
        ) as request, patch.object(Path, "write_text") as write:
            with self.assertRaisesRegex(SystemExit, "Missing SERPAPI_API_KEY"):
                scholar.main()
            request.assert_not_called()
            write.assert_not_called()

    def test_request_uses_author_api_and_large_page(self):
        article = {"title": "Paper", "cited_by": {"value": 12}}
        with patch.dict(scholar.os.environ, {"SERPAPI_API_KEY": "test-key"}), patch.object(
            scholar.urllib.request, "urlopen", return_value=self.response([article])
        ) as request:
            self.assertEqual(scholar.parse_counts(scholar.fetch_profile()), {"paper": 12})
        url = urlsplit(request.call_args.args[0].full_url)
        self.assertEqual(url.netloc, "serpapi.com")
        self.assertEqual(parse_qs(url.query), {
            "engine": ["google_scholar_author"], "author_id": [scholar.SCHOLAR_USER],
            "hl": ["en"], "num": ["100"], "start": ["0"], "api_key": ["test-key"],
        })

    def test_pagination_fetches_older_papers(self):
        for parameter in ("start", "cstart"):
            with self.subTest(parameter=parameter), patch.dict(
                scholar.os.environ, {"SERPAPI_API_KEY": "test-key"}
            ), patch.object(scholar.urllib.request, "urlopen", side_effect=[
                self.response([{"title": "First", "cited_by": {"value": 2}}],
                              "https://serpapi.com/search.json?%s=100" % parameter),
                self.response([{"title": "Older", "cited_by": {"value": 0}}]),
            ]) as request:
                self.assertEqual(scholar.parse_counts(scholar.fetch_profile()), {"first": 2, "older": 0})
                query = parse_qs(urlsplit(request.call_args.args[0].full_url).query)
                self.assertEqual(query["start"], ["100"])

    def test_invalid_pagination_is_failure(self):
        with patch.dict(scholar.os.environ, {"SERPAPI_API_KEY": "test-key"}), patch.object(
            scholar.urllib.request, "urlopen", return_value=self.response(
                [{"title": "Paper", "cited_by": {"value": 1}}],
                "https://serpapi.com/search.json?start=0"
            )
        ):
            with self.assertRaisesRegex(SystemExit, "pagination"):
                scholar.fetch_profile()

    def test_auth_and_quota_failures_are_not_success_or_retried(self):
        for status in (401, 403, 429):
            error = HTTPError("https://serpapi.com/?api_key=secret", status, "secret", {}, None)
            with self.subTest(status=status), patch.object(
                scholar.urllib.request, "urlopen", side_effect=error
            ) as request:
                with self.assertRaises(SystemExit) as caught:
                    scholar.request_profile("secret", 0)
                self.assertIn(str(status), str(caught.exception))
                self.assertNotIn("secret", str(caught.exception))
                self.assertEqual(request.call_count, 1)

    def test_network_failure_retries_without_leaking_key(self):
        with patch.object(scholar.urllib.request, "urlopen", side_effect=URLError(
            "https://serpapi.com/?api_key=secret"
        )) as request, patch.object(scholar.time, "sleep"), patch("sys.stderr", new_callable=io.StringIO) as stderr:
            with self.assertRaises(SystemExit) as caught:
                scholar.request_profile("secret", 0)
            self.assertEqual(request.call_count, 3)
            self.assertNotIn("secret", str(caught.exception) + stderr.getvalue())

    def test_transient_server_failure_can_recover(self):
        error = HTTPError(scholar.API_URL, 503, "Unavailable", {}, None)
        with patch.object(scholar.urllib.request, "urlopen", side_effect=[
            error, self.response([{"title": "Paper", "cited_by": {"value": 1}}])
        ]) as request, patch.object(scholar.time, "sleep"), patch("sys.stderr", new_callable=io.StringIO):
            result = scholar.request_profile("test-key", 0)
            self.assertEqual(scholar.parse_counts(result), {"paper": 1})
            self.assertEqual(request.call_count, 2)

    def test_api_error_and_invalid_json_prevent_all_writes(self):
        for body in (
            b'{"error": "Invalid secret"}', b'{"search_metadata": {"status": "Processing"}}',
            b'<html>Service unavailable</html>', b'[]',
            b'{"search_metadata": {"status": "Success"}, "articles": []}',
        ):
            with self.subTest(body=body), patch.dict(
                scholar.os.environ, {"SERPAPI_API_KEY": "secret"}
            ), patch.object(scholar.urllib.request, "urlopen", return_value=io.BytesIO(body)), patch.object(
                Path, "write_text"
            ) as write:
                with self.assertRaises(SystemExit) as caught:
                    scholar.main()
                self.assertNotIn("secret", str(caught.exception))
                write.assert_not_called()

    def test_missing_count_is_failure(self):
        for cited_by in ({}, {"value": None}, {"value": -1}, {"value": "12"}, {"value": True}):
            with self.subTest(cited_by=cited_by), self.assertRaises(SystemExit):
                scholar.parse_counts({"articles": [{"title": "Paper", "cited_by": cited_by}]})

    def test_ambiguous_titles_are_failure(self):
        with self.assertRaisesRegex(SystemExit, "Ambiguous"):
            scholar.parse_counts({"articles": [
                {"title": "A paper!", "cited_by": {"value": 3}},
                {"title": "A paper", "cited_by": {"value": 4}},
            ]})

    def test_full_refresh_updates_both_pages_and_preserves_markup(self):
        with tempfile.TemporaryDirectory() as directory:
            pages = [Path(directory) / p.name for p in scholar.PAGES]
            originals = [p.read_text(encoding="utf-8") for p in scholar.PAGES]
            titles = [m.group("title") for m in scholar.TOKEN_RE.finditer(originals[0]) if m.group("title")]
            articles = [
                {"title": scholar.html.unescape(title), "cited_by": {"value": 900 + i}}
                for i, title in enumerate(titles)
            ]
            for path, content in zip(pages, originals):
                path.write_text(content, encoding="utf-8")
            with patch.object(scholar, "PAGES", pages), patch.dict(
                scholar.os.environ, {"SERPAPI_API_KEY": "test-key"}
            ), patch.object(scholar.urllib.request, "urlopen", return_value=self.response(articles)):
                scholar.main()
            for path, original in zip(pages, originals):
                updated = path.read_text(encoding="utf-8")
                self.assertEqual(scholar.CITED_BY_RE.sub("Cited by N", original),
                                 scholar.CITED_BY_RE.sub("Cited by N", updated))
                for i in range(10):
                    self.assertIn("Cited by %d" % (900 + i), updated)

    def test_real_pages_match_and_update(self):
        for path in scholar.PAGES:
            page = path.read_text(encoding="utf-8")
            titles = [m.group("title") for m in scholar.TOKEN_RE.finditer(page) if m.group("title")]
            counts = {scholar.normalize(title): 999 for title in titles}
            updated, changed, seen = scholar.rewrite(page, counts)
            self.assertEqual(len(changed), 10)
            self.assertEqual(len(seen), 10)
            self.assertEqual(updated.count("Cited by 999"), 10)

    def test_unmatched_page_prevents_all_writes(self):
        with tempfile.TemporaryDirectory() as directory:
            pages = [Path(directory) / name for name in ("first.html", "second.html")]
            template = '<a style="color: #000000; text-decoration: none;">%s</a><span class="cite-count">Cited by 1</span>'
            originals = [template % "Known", template % "Unknown"]
            for path, content in zip(pages, originals):
                path.write_text(content, encoding="utf-8")
            profile = {"articles": [{"title": "Known", "cited_by": {"value": 2}}]}
            with patch.object(scholar, "PAGES", pages), patch.object(scholar, "fetch_profile", return_value=profile):
                with self.assertRaises(SystemExit):
                    scholar.main()
            self.assertEqual([p.read_text(encoding="utf-8") for p in pages], originals)


if __name__ == "__main__":
    unittest.main()
