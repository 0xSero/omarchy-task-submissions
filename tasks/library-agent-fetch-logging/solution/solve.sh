#!/bin/bash
set -eu
cat > /app/logging_setup.py <<'PY'
"""Process logging configuration for the library server."""
import logging
import logging.handlers
import os
import sys

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
_MARKER = "_library_logging_managed"
_LEVELS = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}


def _remove_managed(root):
    for handler in list(root.handlers):
        if getattr(handler, _MARKER, False):
            root.removeHandler(handler)
            try:
                handler.close()
            except Exception:
                pass


def configure_logging(environ=None, stream=None):
    env = os.environ if environ is None else environ
    target_stream = sys.stderr if stream is None else stream
    level_name = str(env.get("LOG_LEVEL", "INFO")).upper()
    level = _LEVELS.get(level_name, logging.INFO)

    root = logging.getLogger()
    _remove_managed(root)
    root.setLevel(level)
    formatter = logging.Formatter(LOG_FORMAT)

    stream_handler = logging.StreamHandler(target_stream)
    stream_handler.setFormatter(formatter)
    setattr(stream_handler, _MARKER, True)
    root.addHandler(stream_handler)

    log_file = env.get("LOG_FILE", "logs/app.log")
    if log_file:
        path = os.fspath(log_file)
        try:
            parent = os.path.dirname(path)
            if parent:
                os.makedirs(parent, exist_ok=True)
            file_handler = logging.handlers.RotatingFileHandler(
                path,
                maxBytes=1024 * 1024,
                backupCount=5,
                encoding="utf-8",
            )
            file_handler.setFormatter(formatter)
            setattr(file_handler, _MARKER, True)
            root.addHandler(file_handler)
        except OSError as exc:
            logging.getLogger("library.logging").warning(
                "file logging disabled: %s (%s)", path, exc
            )
    return root
PY
cat > /app/catalog.py <<'PY'
"""Open Library catalog client and request throttling."""
import os
import re
import threading
import time
from datetime import date

SEARCH_URL = "https://openlibrary.org/search.json"
SEARCH_FIELDS = "key,title,author_name,publish_date"
DEFAULT_USER_AGENT = "VirtualLibrary/0.1.0 (+https://openlibrary.org)"
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class RateLimiter:
    def __init__(self, max_per_second=2.0, monotonic=None, sleep=None):
        if max_per_second <= 0:
            raise ValueError("max_per_second must be positive")
        self._interval = 1.0 / float(max_per_second)
        self._now = monotonic or time.monotonic
        self._sleep = sleep or time.sleep
        self._lock = threading.Lock()
        self._next_allowed = None

    def wait(self):
        with self._lock:
            now = self._now()
            if self._next_allowed is None or now >= self._next_allowed:
                slot = now
            else:
                delay = self._next_allowed - now
                if delay > 0:
                    self._sleep(delay)
                slot = self._next_allowed
            self._next_allowed = slot + self._interval


def _release_date(dates):
    best = None
    if isinstance(dates, list):
        for raw in dates:
            if not isinstance(raw, str):
                continue
            raw = raw.strip()
            if not _DATE_RE.fullmatch(raw):
                continue
            try:
                parsed = date.fromisoformat(raw)
            except ValueError:
                continue
            if best is None or parsed < best:
                best = parsed
    return best.isoformat() if best is not None else None


def _normalize(doc):
    if not isinstance(doc, dict):
        return None
    title = doc.get("title")
    if not isinstance(title, str):
        return None
    title = title.strip()
    if not title:
        return None
    authors = doc.get("author_name")
    if not isinstance(authors, list) or not authors:
        return None
    author = authors[0]
    if not isinstance(author, str):
        return None
    author = author.strip()
    if not author:
        return None
    key = doc.get("key")
    if not isinstance(key, str):
        return None
    work_id = key.strip().split("/")[-1]
    if not work_id:
        return None
    return {
        "title": title,
        "author": author,
        "release_date": _release_date(doc.get("publish_date")),
        "source": f"openlibrary:{work_id}",
    }


_shared_limiter = RateLimiter(2.0)


class OpenLibraryClient:
    def __init__(self, requester, limiter=None):
        self.requester = requester
        self.limiter = limiter if limiter is not None else _shared_limiter

    def search(self, title):
        self.limiter.wait()
        user_agent = os.environ.get("OPENLIBRARY_USER_AGENT") or DEFAULT_USER_AGENT
        response = self.requester(
            SEARCH_URL,
            params={"title": title, "fields": SEARCH_FIELDS},
            headers={"User-Agent": user_agent},
        )
        docs = response.get("docs", []) if isinstance(response, dict) else []
        if docs is None:
            docs = []
        results = []
        for doc in docs:
            normalized = _normalize(doc)
            if normalized is not None:
                results.append(normalized)
        return results
PY
cat > /app/library.py <<'PY'
"""Virtual library storage and agent prompt routing."""
import logging


class StorageError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


class Library:
    def __init__(self):
        self.books = {}
        self.loans = {}
        self._next_id = 1

    def add_book(self, title, author, release_date=None):
        book = {
            "id": self._next_id,
            "title": title,
            "author": author,
            "release_date": release_date,
        }
        self.books[self._next_id] = book
        self._next_id += 1
        return dict(book)

    def _resolve(self, ref):
        if isinstance(ref, int) and not isinstance(ref, bool):
            if ref in self.books:
                return self.books[ref]
            raise StorageError(404, f"unknown book {ref}")
        if isinstance(ref, str):
            needle = ref.strip().casefold()
            if needle:
                for book_id in sorted(self.books):
                    if self.books[book_id]["title"].strip().casefold() == needle:
                        return self.books[book_id]
            raise StorageError(404, f"unknown book {ref}")
        raise StorageError(404, f"unknown book {ref!r}")

    def borrow_book(self, user_id, ref):
        book = self._resolve(ref)
        if book["id"] in self.loans:
            raise StorageError(409, "book already borrowed")
        self.loans[book["id"]] = user_id
        return dict(book)

    def return_book(self, user_id, ref):
        book = self._resolve(ref)
        if self.loans.get(book["id"]) != user_id:
            if book["id"] in self.loans:
                raise StorageError(409, "book borrowed by another user")
            raise StorageError(409, "book not borrowed")
        del self.loans[book["id"]]
        return dict(book)

    def acquire_book(self, user_id, catalog, title):
        if catalog is None:
            raise StorageError(404, f"not found anywhere: {title}")
        results = catalog.search(title)
        if not results:
            raise StorageError(404, f"not found anywhere: {title}")
        first = results[0]
        book = self.add_book(first["title"], first["author"], first.get("release_date"))
        return self.borrow_book(user_id, book["id"])

    def handle_prompt(self, user_id, route, catalog=None):
        log = logging.getLogger("library.agent")
        tool = route.get("tool")
        args = route.get("args") or {}
        prompt = route.get("prompt")
        prompt_len = len(prompt) if isinstance(prompt, str) else 0
        log.info("agent prompt len=%d", prompt_len)
        log.info("agent decided tool=%s", tool)
        try:
            if tool == "borrow_book":
                ref = args["book_ref"]
                try:
                    book = self.borrow_book(user_id, ref)
                    result = {"status": "borrowed", "book": book}
                except StorageError as exc:
                    if exc.code == 404 and isinstance(ref, str) and catalog is not None:
                        log.info("agent borrow miss, falling back to acquire")
                        book = self.acquire_book(user_id, catalog, ref)
                        result = {"status": "acquired", "book": book}
                    else:
                        raise
            elif tool == "acquire_book":
                book = self.acquire_book(user_id, catalog, args["title"])
                result = {"status": "acquired", "book": book}
            elif tool == "return_book":
                book = self.return_book(user_id, args["book_ref"])
                result = {"status": "returned", "book": book}
            else:
                raise ValueError(f"unknown tool {tool!r}")
        except StorageError:
            log.info("agent outcome tool=%s status=error", tool)
            raise
        log.info("agent outcome tool=%s status=%s", tool, result["status"])
        return result
PY
