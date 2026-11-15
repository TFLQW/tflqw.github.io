import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "scholar", Path(__file__).with_name("update_scholar_citations.py")
)
scholar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scholar)


class RefreshTests(unittest.TestCase):
    def test_access_denied_is_failure(self):
        with patch.object(scholar, "scrape", side_effect=scholar.ScholarAccessDeniedError("403")):
            with self.assertRaises(SystemExit):
                scholar.fetch_profile()

    def test_missing_count_is_failure(self):
        with self.assertRaises(SystemExit):
            scholar.parse_counts('<tr class="gsc_a_tr"><a href="/paper" class="gsc_a_at">Paper</a></tr>')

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
            with patch.object(scholar, "PAGES", pages), patch.object(scholar, "fetch_profile", return_value="profile"), patch.object(scholar, "parse_counts", return_value={"known": 2}):
                with self.assertRaises(SystemExit):
                    scholar.main()
            self.assertEqual([p.read_text(encoding="utf-8") for p in pages], originals)


if __name__ == "__main__":
    unittest.main()
