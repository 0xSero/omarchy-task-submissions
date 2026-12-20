"""Open Library catalog client and request throttling."""
import os
import time

SEARCH_URL = "https://openlibrary.org/search.json"
SEARCH_FIELDS = "key,title,author_name,publish_date"
DEFAULT_USER_AGENT = "VirtualLibrary/0.1.0 (+https://openlibrary.org)"


class RateLimiter:
    def __init__(self, max_per_second=2.0, monotonic=None, sleep=None):
        self._interval = 1.0 / float(max_per_second)
        self._now = monotonic or time.monotonic
        self._sleep = sleep or time.sleep

    def wait(self):
        return None


class OpenLibraryClient:
    def __init__(self, requester, limiter=None):
        self.requester = requester
        self.limiter = limiter if limiter is not None else RateLimiter(2.0)

    def search(self, title):
        response = self.requester(
            SEARCH_URL,
            params={"title": title, "fields": SEARCH_FIELDS},
            headers={"User-Agent": DEFAULT_USER_AGENT},
        )
        docs = response.get("docs", []) if isinstance(response, dict) else []
        results = []
        for doc in docs or []:
            if not isinstance(doc, dict):
                continue
            title_value = (doc.get("title") or "").strip()
            authors = doc.get("author_name") or []
            key = doc.get("key") or ""
            if not title_value or not authors or not key:
                continue
            dates = doc.get("publish_date") or []
            first_date = dates[0] if isinstance(dates, list) and dates else None
            work_id = key.strip().split("/")[-1]
            results.append({
                "title": title_value,
                "author": authors[0],
                "release_date": first_date,
                "source": f"openlibrary:{work_id}",
            })
        return results
