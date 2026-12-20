import contextlib
import io
import logging
import logging.handlers
import os
import sys
import tempfile

sys.path.insert(0, "/app")
import catalog
import library
from catalog import (
    DEFAULT_USER_AGENT,
    SEARCH_FIELDS,
    SEARCH_URL,
    OpenLibraryClient,
    RateLimiter,
)
from library import Library, StorageError
from logging_setup import configure_logging


def flush_root():
    for handler in logging.getLogger().handlers:
        handler.flush()


def rotating_handlers():
    root = logging.getLogger()
    return [h for h in root.handlers if isinstance(h, logging.handlers.RotatingFileHandler)]


def test_logging_file_persistence_and_idempotency():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "logs", "app.log")
        s1 = io.StringIO()
        root = configure_logging({"LOG_FILE": path, "LOG_LEVEL": "INFO"}, stream=s1)
        assert root is logging.getLogger()
        logger = logging.getLogger("library.logtest")
        logger.info("first persisted line")
        flush_root()
        assert "first persisted line" in s1.getvalue()
        assert os.path.isfile(path), "log file must be created"
        with open(path, encoding="utf-8") as handle:
            content = handle.read()
        assert "first persisted line" in content
        rotations = rotating_handlers()
        assert len(rotations) == 1, rotations
        assert rotations[0].maxBytes == 1024 * 1024
        assert rotations[0].backupCount == 5
        assert rotations[0].baseFilename == os.path.abspath(path)

        s2 = io.StringIO()
        configure_logging({"LOG_FILE": path, "LOG_LEVEL": "INFO"}, stream=s2)
        logger.info("second persisted line")
        flush_root()
        assert s2.getvalue().count("second persisted line") == 1, "reconfigure must not duplicate handlers"
        assert "second persisted line" not in s1.getvalue(), "old managed handler must be replaced"
        assert len(rotating_handlers()) == 1
        with open(path, encoding="utf-8") as handle:
            content = handle.read()
        assert content.count("first persisted line") == 1
        assert content.count("second persisted line") == 1
        assert "first persisted line" in content, "restart must append, not truncate"


def test_logging_default_path_disable_and_levels():
    old_cwd = os.getcwd()
    with tempfile.TemporaryDirectory() as td:
        os.chdir(td)
        try:
            stream = io.StringIO()
            configure_logging({"LOG_LEVEL": "INFO"}, stream=stream)
            logging.getLogger("library.defaultpath").info("default path msg")
            flush_root()
            default_path = os.path.join(td, "logs", "app.log")
            assert os.path.isfile(default_path), "LOG_FILE should default to logs/app.log"
            with open(default_path, encoding="utf-8") as handle:
                assert "default path msg" in handle.read()
        finally:
            os.chdir(old_cwd)

    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "app.log")
        configure_logging({"LOG_FILE": path, "LOG_LEVEL": "INFO"}, stream=io.StringIO())
        logging.getLogger("library.off").info("before disable")
        flush_root()
        s_off = io.StringIO()
        configure_logging({"LOG_FILE": "", "LOG_LEVEL": "INFO"}, stream=s_off)
        assert rotating_handlers() == [], "empty LOG_FILE must disable file logging"
        logging.getLogger("library.off").info("after disable")
        flush_root()
        assert "after disable" in s_off.getvalue()
        with open(path, encoding="utf-8") as handle:
            content = handle.read()
        assert "before disable" in content and "after disable" not in content

    s_debug = io.StringIO()
    configure_logging({"LOG_FILE": "", "LOG_LEVEL": "debug"}, stream=s_debug)
    dbg_logger = logging.getLogger("library.levels")
    dbg_logger.debug("debug-visible")
    dbg_logger.info("info-visible")
    assert "debug-visible" in s_debug.getvalue()
    assert "info-visible" in s_debug.getvalue()

    s_warn = io.StringIO()
    configure_logging({"LOG_FILE": "", "LOG_LEVEL": "WARNING"}, stream=s_warn)
    dbg_logger.info("info-hidden")
    dbg_logger.warning("warning-visible")
    assert "info-hidden" not in s_warn.getvalue()
    assert "warning-visible" in s_warn.getvalue()

    s_bad = io.StringIO()
    configure_logging({"LOG_FILE": "", "LOG_LEVEL": "NOT_A_LEVEL"}, stream=s_bad)
    dbg_logger.info("fallback-info")
    assert "fallback-info" in s_bad.getvalue()


def test_logging_unwritable_file_keeps_stderr():
    with tempfile.TemporaryDirectory() as td:
        blocker = os.path.join(td, "not-a-directory")
        with open(blocker, "w", encoding="utf-8") as handle:
            handle.write("file")
        bad_path = os.path.join(blocker, "app.log")
        stream = io.StringIO()
        configure_logging({"LOG_FILE": bad_path, "LOG_LEVEL": "INFO"}, stream=stream)
        assert rotating_handlers() == []
        text = stream.getvalue()
        assert "WARNING" in text and "file logging disabled" in text, text
        logging.getLogger("library.badpath").info("still logs to stderr")
        flush_root()
        assert "still logs to stderr" in stream.getvalue()


class FakeClock:
    def __init__(self):
        self.t = 0.0
        self.sleeps = []

    def now(self):
        return self.t

    def sleep(self, delay):
        self.sleeps.append(delay)
        self.t += delay


class FakeRequester:
    def __init__(self, response=None):
        self.response = {"docs": []} if response is None else response
        self.calls = []

    def __call__(self, url, params=None, headers=None):
        self.calls.append({"url": url, "params": params, "headers": headers})
        return self.response


def test_rate_limiter_schedule():
    for bad in (0, -1):
        try:
            RateLimiter(bad)
        except ValueError:
            pass
        else:
            raise AssertionError("non-positive max_per_second must raise ValueError")

    clock = FakeClock()
    limiter = RateLimiter(2.0, clock.now, clock.sleep)
    limiter.wait()
    assert clock.sleeps == [] and clock.t == 0.0
    limiter.wait()
    assert len(clock.sleeps) == 1 and abs(clock.sleeps[0] - 0.5) < 1e-9, clock.sleeps
    assert abs(clock.t - 0.5) < 1e-9
    clock.t = 0.7
    limiter.wait()
    assert len(clock.sleeps) == 2 and abs(clock.sleeps[-1] - 0.3) < 1e-9, clock.sleeps
    assert abs(clock.t - 1.0) < 1e-9
    clock.t = 5.0
    limiter.wait()
    assert len(clock.sleeps) == 2, "idle gap must not sleep"
    assert clock.t == 5.0
    limiter.wait()
    assert len(clock.sleeps) == 3 and abs(clock.sleeps[-1] - 0.5) < 1e-9


def test_catalog_request_contract_and_normalization():
    old_ua = os.environ.get("OPENLIBRARY_USER_AGENT")
    os.environ["OPENLIBRARY_USER_AGENT"] = "TestAgent/9"
    try:
        docs = [
            {"key": "/works/OL1W", "title": "  Dune  ", "author_name": [" Frank Herbert ", "Other"],
             "publish_date": ["1993", "June 1987", "May 15, 1980", "2018-11-01", "2014-02-03"]},
            {"key": "OL2", "title": "No Date", "author_name": ["A"], "publish_date": ["1993", "June 1987"]},
            {"key": "OL3", "title": "   ", "author_name": ["A"], "publish_date": []},
            {"key": "OL4", "title": "No Author", "author_name": [], "publish_date": []},
            {"key": "/works/", "title": "No Key", "author_name": ["A"], "publish_date": []},
            {"key": "OL5", "title": "Bad Dates", "author_name": ["B"],
             "publish_date": ["2026-02-30", "2020-01-01", "2019-01-02"]},
            "not-a-doc",
        ]
        req = FakeRequester({"docs": docs})
        clock = FakeClock()
        client = OpenLibraryClient(req, limiter=RateLimiter(2.0, clock.now, clock.sleep))
        results = client.search("Dune")
        assert len(req.calls) == 1
        call = req.calls[0]
        assert call["url"] == SEARCH_URL
        assert call["params"]["title"] == "Dune"
        assert call["params"]["fields"] == SEARCH_FIELDS
        assert call["headers"]["User-Agent"] == "TestAgent/9"
        assert results == [
            {"title": "Dune", "author": "Frank Herbert", "release_date": "2014-02-03", "source": "openlibrary:OL1W"},
            {"title": "No Date", "author": "A", "release_date": None, "source": "openlibrary:OL2"},
            {"title": "Bad Dates", "author": "B", "release_date": "2019-01-02", "source": "openlibrary:OL5"},
        ], results
    finally:
        if old_ua is None:
            os.environ.pop("OPENLIBRARY_USER_AGENT", None)
        else:
            os.environ["OPENLIBRARY_USER_AGENT"] = old_ua

    req2 = FakeRequester({"docs": None})
    client2 = OpenLibraryClient(req2, limiter=RateLimiter(2.0, FakeClock().now, FakeClock().sleep))
    assert client2.search("nothing") == []
    assert req2.calls[0]["headers"]["User-Agent"] == DEFAULT_USER_AGENT


def test_catalog_shared_limiter_across_clients():
    c1 = OpenLibraryClient(FakeRequester())
    c2 = OpenLibraryClient(FakeRequester())
    assert c1.limiter is c2.limiter, "default clients must share one process-wide limiter"

    clock = FakeClock()
    limiter = RateLimiter(2.0, clock.now, clock.sleep)
    req1 = FakeRequester()
    req2 = FakeRequester()
    a = OpenLibraryClient(req1, limiter=limiter)
    b = OpenLibraryClient(req2, limiter=limiter)
    assert a.limiter is limiter and b.limiter is limiter
    a.search("first")
    b.search("second")
    assert len(req1.calls) == 1 and len(req2.calls) == 1
    assert len(clock.sleeps) == 1 and abs(clock.sleeps[0] - 0.5) < 1e-9, clock.sleeps


class ListHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records = []

    def emit(self, record):
        self.records.append(record)


@contextlib.contextmanager
def capture_agent():
    logger = logging.getLogger("library.agent")
    old_level = logger.level
    handler = ListHandler()
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        yield handler.records
    finally:
        logger.removeHandler(handler)
        logger.setLevel(old_level)


class FakeCatalog:
    def __init__(self, results):
        self.results = [dict(r) for r in results]
        self.queries = []

    def search(self, title):
        self.queries.append(title)
        return [dict(r) for r in self.results]


DUNE = {
    "title": "Dune",
    "author": "Frank Herbert",
    "release_date": "1965-08-01",
    "source": "openlibrary:OL1W",
}


def test_library_storage_healthy_behavior():
    lib = Library()
    b1 = lib.add_book("Clean Code", "Robert Martin", "2008-08-01")
    b2 = lib.add_book("Dune", "Frank Herbert")
    assert b1["id"] == 1 and b2["id"] == 2
    assert lib.books[1]["title"] == "Clean Code" and lib.loans == {}
    borrowed = lib.borrow_book(10, "  clean code ")
    assert borrowed["id"] == 1 and lib.loans == {1: 10}
    try:
        lib.borrow_book(11, 1)
    except StorageError as exc:
        assert exc.code == 409 and exc.message
    else:
        raise AssertionError("duplicate loan must raise 409")
    returned = lib.return_book(10, "CLEAN CODE")
    assert returned["id"] == 1 and lib.loans == {}
    assert lib.borrow_book(11, 1)["id"] == 1
    try:
        lib.return_book(10, 2)
    except StorageError as exc:
        assert exc.code == 409
    else:
        raise AssertionError("returning a non-loaned book must raise 409")
    try:
        lib.borrow_book(1, 999)
    except StorageError as exc:
        assert exc.code == 404
    else:
        raise AssertionError("missing id must raise 404")


def test_prompt_borrow_fallback_and_logs():
    with capture_agent() as records:
        lib = Library()
        cat = FakeCatalog([DUNE])
        result = lib.handle_prompt(
            1,
            {"tool": "borrow_book", "args": {"book_ref": "dune"}, "prompt": "borrow dune"},
            catalog=cat,
        )
    assert result["status"] == "acquired", result
    assert result["book"]["id"] == 1 and result["book"]["title"] == "Dune"
    assert lib.loans == {1: 1} and len(lib.books) == 1
    assert cat.queries == ["dune"], cat.queries
    msgs = [r.getMessage() for r in records if r.levelno == logging.INFO]
    assert any(m.startswith("agent prompt") and "len=11" in m for m in msgs), msgs
    assert any("agent decided tool=borrow_book" in m for m in msgs), msgs
    assert any("falling back to acquire" in m for m in msgs), msgs
    assert any("agent outcome tool=borrow_book status=acquired" in m for m in msgs), msgs


def test_prompt_catalog_miss_and_no_fallback_paths():
    with capture_agent() as records:
        lib = Library()
        cat = FakeCatalog([])
        try:
            lib.handle_prompt(1, {"tool": "borrow_book", "args": {"book_ref": "Missing"}}, catalog=cat)
        except StorageError as exc:
            assert exc.code == 404 and "not found anywhere" in exc.message, exc.message
        else:
            raise AssertionError("catalog miss must raise 404")
    assert cat.queries == ["Missing"]
    assert lib.books == {} and lib.loans == {}
    msgs = [r.getMessage() for r in records if r.levelno == logging.INFO]
    assert any("falling back to acquire" in m for m in msgs), msgs
    assert any("agent outcome tool=borrow_book status=error" in m for m in msgs), msgs

    with capture_agent() as records:
        lib2 = Library()
        cat2 = FakeCatalog([DUNE])
        try:
            lib2.handle_prompt(1, {"tool": "borrow_book", "args": {"book_ref": 999}}, catalog=cat2)
        except StorageError as exc:
            assert exc.code == 404
        else:
            raise AssertionError("missing numeric id must raise 404")
    assert cat2.queries == [], "numeric id misses must not search the catalog"
    msgs = [r.getMessage() for r in records]
    assert not any("falling back" in m for m in msgs), msgs

    lib3 = Library()
    lib3.add_book("Dune", "Frank Herbert")
    cat3 = FakeCatalog([DUNE])
    first = lib3.handle_prompt(1, {"tool": "borrow_book", "args": {"book_ref": "DUNE"}}, catalog=cat3)
    assert first["status"] == "borrowed"
    assert cat3.queries == [], "successful local borrow must not search"
    try:
        lib3.handle_prompt(2, {"tool": "borrow_book", "args": {"book_ref": "dune"}}, catalog=cat3)
    except StorageError as exc:
        assert exc.code == 409
    else:
        raise AssertionError("conflict must raise 409")
    assert cat3.queries == [], "409 conflicts must not search the catalog"

    lib4 = Library()
    with capture_agent() as records:
        try:
            lib4.handle_prompt(1, {"tool": "borrow_book", "args": {"book_ref": "Unknown"}})
        except StorageError as exc:
            assert exc.code == 404
        else:
            raise AssertionError("missing title with no catalog must raise 404")
    assert lib4.books == {}
    msgs = [r.getMessage() for r in records]
    assert not any("falling back" in m for m in msgs), msgs
    assert any("status=error" in m for m in msgs), msgs


def test_direct_acquire_return_and_log_persistence():
    with capture_agent() as records:
        lib = Library()
        cat = FakeCatalog([DUNE])
        result = lib.handle_prompt(2, {"tool": "acquire_book", "args": {"title": "Dune"}}, catalog=cat)
        assert result["status"] == "acquired" and result["book"]["id"] == 1
        assert cat.queries == ["Dune"]
        returned = lib.handle_prompt(2, {"tool": "return_book", "args": {"book_ref": 1}}, catalog=cat)
        assert returned["status"] == "returned" and lib.loans == {}
        assert cat.queries == ["Dune"]
    msgs = [r.getMessage() for r in records if r.levelno == logging.INFO]
    assert any(m.startswith("agent prompt") and "len=0" in m for m in msgs), msgs
    assert any("agent outcome tool=acquire_book status=acquired" in m for m in msgs), msgs
    assert any("agent outcome tool=return_book status=returned" in m for m in msgs), msgs

    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "logs", "app.log")
        stream = io.StringIO()
        configure_logging({"LOG_FILE": path, "LOG_LEVEL": "INFO"}, stream=stream)
        lib2 = Library()
        cat2 = FakeCatalog([DUNE])
        with capture_agent():
            lib2.handle_prompt(
                3,
                {"tool": "borrow_book", "args": {"book_ref": "dune"}, "prompt": "find dune"},
                catalog=cat2,
            )
        flush_root()
        with open(path, encoding="utf-8") as handle:
            content = handle.read()
        for expected in (
            "agent prompt len=9",
            "agent decided tool=borrow_book",
            "falling back to acquire",
            "agent outcome tool=borrow_book status=acquired",
        ):
            assert expected in content, (expected, content)
            assert expected in stream.getvalue(), (expected, stream.getvalue())


if __name__ == "__main__":
    test_logging_file_persistence_and_idempotency()
    test_logging_default_path_disable_and_levels()
    test_logging_unwritable_file_keeps_stderr()
    test_rate_limiter_schedule()
    test_catalog_request_contract_and_normalization()
    test_catalog_shared_limiter_across_clients()
    test_library_storage_healthy_behavior()
    test_prompt_borrow_fallback_and_logs()
    test_prompt_catalog_miss_and_no_fallback_paths()
    test_direct_acquire_return_and_log_persistence()
    print("ok")
