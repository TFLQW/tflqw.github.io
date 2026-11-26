#!/usr/bin/env python3
"""Refresh the Google Scholar "Cited by" counters on the publication pages.

Fetches per-paper counts through SerpApi's Google Scholar Author API and writes
them into the existing ``class="cite-count"`` spans on the publication pages.
Requires SERPAPI_API_KEY. Fetch or validation failures exit unsuccessfully and
leave both pages unchanged.
"""

import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SCHOLAR_USER = "lNvHzJEAAAAJ"
API_URL = "https://serpapi.com/search.json"
PAGES = [
    Path(__file__).resolve().parents[2] / name
    for name in ("P_by_year.html", "P_by_type.html")
]

TOKEN_RE = re.compile(
    r'<a style="color: #000000; text-decoration: none;">(?P<title>.*?)</a>'
    r'|(?P<badge><span class="cite-count"[^>]*>.*?Cited by (?P<count>\d+)</span>)',
    re.S,
)
CITED_BY_RE = re.compile(r"Cited by \d+")


def normalize(text):
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    text = text.replace("\u2013", "-").replace("\u2014", "-").replace("\xa0", " ")
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def request_profile(api_key, start, attempts=3):
    """Request a page, retrying only network/server failures; never log the key."""
    query = urllib.parse.urlencode({
        "engine": "google_scholar_author",
        "author_id": SCHOLAR_USER,
        "hl": "en",
        "num": 100,
        "start": start,
        "api_key": api_key,
    })
    request = urllib.request.Request(
        API_URL + "?" + query, headers={"Accept": "application/json"}
    )
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                result = json.load(response)
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code in (401, 403, 429):
                raise SystemExit(
                    "SerpApi HTTP %d: check SERPAPI_API_KEY and account quota. "
                    "No pages were written." % exc.code
                ) from None
            if exc.code < 500:
                raise SystemExit("SerpApi HTTP %d; no pages were written." % exc.code) from None
            last_error = "SerpApi HTTP %d" % exc.code
        except (urllib.error.URLError, TimeoutError, OSError):
            last_error = "SerpApi network request failed"
        except (ValueError, UnicodeError):
            raise SystemExit("SerpApi returned invalid JSON; no pages were written.") from None
        else:
            if not isinstance(result, dict):
                raise SystemExit("SerpApi returned an invalid response; no pages were written.")
            if result.get("error") or result.get("search_metadata", {}).get("status") != "Success":
                # Do not print the response: it can contain the authenticated URL.
                raise SystemExit(
                    "SerpApi search failed: check the API key, quota and service status. "
                    "No pages were written."
                )
            return result
        print(
            "  attempt %d/%d failed: %s" % (attempt, attempts, last_error),
            file=sys.stderr,
        )
        if attempt < attempts:
            time.sleep(5 * attempt)
    raise SystemExit("%s; no pages were written." % last_error)


def fetch_profile():
    api_key = os.environ.get("SERPAPI_API_KEY", "").strip()
    if not api_key:
        raise SystemExit(
            "Missing SERPAPI_API_KEY. Add it under Settings > Secrets and variables "
            "> Actions > Repository secrets. No pages were written."
        )
    articles = []
    start = 0
    for _ in range(20):
        result = request_profile(api_key, start)
        batch = result.get("articles")
        if not isinstance(batch, list) or not batch:
            raise SystemExit("SerpApi returned no publications; no pages were written.")
        articles.extend(batch)
        next_url = result.get("serpapi_pagination", {}).get("next")
        if not next_url:
            return {"articles": articles}
        # Rebuild requests against API_URL, keeping the key out of pagination URLs.
        # Current responses use start; older examples use cstart.
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(next_url).query)
        offset = query.get("start", query.get("cstart", [""]))[0]
        if not offset.isdigit() or int(offset) <= start:
            raise SystemExit("Invalid SerpApi pagination; no pages were written.")
        start = int(offset)
    raise SystemExit("SerpApi pagination limit reached; no pages were written.")


def parse_counts(profile):
    counts = {}
    for article in profile["articles"]:
        title = article.get("title")
        if not isinstance(title, str) or not normalize(title):
            raise SystemExit("Missing publication title; no pages were written.")
        count = article.get("cited_by", {}).get("value")
        if type(count) is not int or count < 0:
            raise SystemExit("Missing or invalid citation count for: %s" % title)
        key = normalize(title)
        if key in counts and counts[key] != count:
            raise SystemExit("Ambiguous Scholar publication title: %s" % title)
        counts[key] = count
    if not counts:
        raise SystemExit("No publications found on the Google Scholar profile")
    return counts


def rewrite(page, counts):
    changed = []
    seen = set()
    current = None
    pieces = []
    last = 0
    for match in TOKEN_RE.finditer(page):
        pieces.append(page[last:match.start()])
        last = match.end()

        if match.group("title") is not None:
            current = normalize(match.group("title"))
            pieces.append(match.group(0))
            continue

        entry = counts.get(current) if current else None
        if entry is None:
            pieces.append(match.group(0))
            continue

        seen.add(current)
        badge = CITED_BY_RE.sub("Cited by %d" % entry, match.group(0), count=1)

        old = int(match.group("count"))
        if old != entry:
            changed.append((current, old, entry))
        pieces.append(badge)

    pieces.append(page[last:])
    return "".join(pieces), changed, seen


def main():
    profile = fetch_profile()
    counts = parse_counts(profile)

    pending = []
    for path in PAGES:
        page = path.read_text(encoding="utf-8")
        updated, changed, seen = rewrite(page, counts)
        badge_count = sum(1 for match in TOKEN_RE.finditer(page) if match.group("badge"))
        matched_count = sum(
            1 for match in TOKEN_RE.finditer(updated) if match.group("badge")
        )
        if not badge_count or len(seen) != badge_count or matched_count != badge_count:
            raise SystemExit(
                "%s: matched %d of %d citation badges; refresh aborted. "
                "Check publication titles against Google Scholar. No pages were written."
                % (path.name, len(seen), badge_count)
            )
        print("%s: verified %d citation badges against Google Scholar." % (path.name, badge_count))
        pending.append((path, page, updated, changed))

        missing = [key for key in counts if key not in seen]
        if missing:
            print(
                "Warning: %s has no badge for %d Scholar entries:"
                % (path.name, len(missing)),
                file=sys.stderr,
            )
            for key in missing:
                print("  - " + key, file=sys.stderr)

    for path, page, updated, changed in pending:
        if updated == page:
            print("%s: citation counts are already up to date." % path.name)
            continue

        path.write_text(updated, encoding="utf-8", newline="")
        print("%s: updated %d citation count(s)" % (path.name, len(changed)))
        for key, before, after in changed:
            print("  %s: %d -> %d" % (key, before, after))


if __name__ == "__main__":
    main()
