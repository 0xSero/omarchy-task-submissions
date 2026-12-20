# Library agent cannot acquire missing books and its logs disappear

The virtual library agent routes borrow/acquire/return prompts, searches Open
Library, and logs what it decided. Users hit 404s when borrowing a title that
is not in the local catalog yet, logs go only to stderr so they disappear when
the server restarts, multiple catalog clients ignore the 2 requests/second
limit, and imported release dates are inconsistent.

Repair `/app/logging_setup.py`, `/app/catalog.py`, and `/app/library.py`. Use
only the Python standard library; tests inject fake requesters and clocks.

## Logging setup (`/app/logging_setup.py`)

`configure_logging(environ=None, stream=None)` configures the root logger and
returns it. `environ` defaults to `os.environ` and `stream` to `sys.stderr`.

- Log level comes from `LOG_LEVEL` (case-insensitive), defaulting to `INFO`;
  unknown values fall back to `INFO`.
- Always install a `StreamHandler` to `stream` using
  `LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"`.
- File output: `LOG_FILE` defaults to `logs/app.log`. When `LOG_FILE` is the
  empty string, use no file handler. Otherwise create parent directories and
  attach a UTF-8 `RotatingFileHandler` with `maxBytes=1024 * 1024`, 5 backup
  files, and append mode; it must preserve existing log lines across repeated
  configuration/restarts.
- If the file path cannot be created or opened (`OSError`), do not raise:
  keep stderr logging working and emit one `WARNING` on logger
  `library.logging` whose message contains `"file logging disabled"`.
- Calling `configure_logging` again must replace the handlers it previously
  installed instead of duplicating them, while leaving unrelated handlers
  alone.

## Catalog client (`/app/catalog.py`)

Expose `SEARCH_URL = "https://openlibrary.org/search.json"`,
`SEARCH_FIELDS = "key,title,author_name,publish_date"`, and
`DEFAULT_USER_AGENT` (a non-empty identifying string).

`RateLimiter(max_per_second=2.0, monotonic=None, sleep=None)` is thread-safe
and enforces at most `max_per_second` calls. `max_per_second <= 0` raises
`ValueError`. `wait()` schedules slots spaced by `1 / max_per_second`: if the
current monotonic time is already at or past the next slot, it does not sleep
and the slot is the current time; otherwise it sleeps exactly until the next
slot. After waiting, the next slot advances by one interval.

`OpenLibraryClient(requester, limiter=None)` exposes `.limiter` and
`.search(title)`:

- `requester(url, params=params, headers=headers)` is called with
  `SEARCH_URL`, `params` containing `title=<title>` and
  `fields=SEARCH_FIELDS`, and a `User-Agent` header from the
  `OPENLIBRARY_USER_AGENT` environment variable when set, otherwise
  `DEFAULT_USER_AGENT`.
- Every request calls `self.limiter.wait()` first. Clients created without an
  explicit limiter share one process-wide default `RateLimiter` so the 2/s
  limit applies across client instances.
- `search` reads the returned dict's `docs` list (missing/None means empty)
  and returns normalized book dicts in order, skipping malformed docs. A doc
  is valid when it has a non-empty string `title` (trimmed), a non-empty
  `author_name` list whose first element is a non-empty string (trimmed), and
  a non-empty string `key`. Normalized dict:
  `{"title", "author", "release_date", "source"}`. `source` is
  `"openlibrary:" + work_id`, where `work_id` is the last `/`-separated part
  of the trimmed key. `release_date` is the earliest valid strict
  `YYYY-MM-DD` string in the `publish_date` list, returned as that ISO string,
  or `None` when no entry is a real full ISO date.

## Library agent (`/app/library.py`)

`StorageError(Exception)` exposes `.code` and `.message`; its string form is
the message. `Library` exposes `books` (dict id -> book dict with
`id`, `title`, `author`, `release_date`) and `loans` (dict book id -> user id),
with ids assigned from 1 in order.

- `add_book(title, author, release_date=None)` adds and returns the book.
- `borrow_book(user_id, ref)` resolves `ref`: an integer (non-bool) book id,
  or a case-insensitive trimmed exact title match choosing the lowest id.
  Unknown `ref` raises `StorageError(404, ...)`; a book already in `loans`
  raises `StorageError(409, ...)`. On success records the loan and returns the
  book dict.
- `return_book(user_id, ref)` resolves similarly; missing book raises 404;
  a book not loaned to that user raises `StorageError(409, ...)`. On success
  removes the loan and returns the book dict.
- `acquire_book(user_id, catalog, title)` searches `catalog` when present;
  a missing catalog or empty search result raises `StorageError(404, ...)`
  with `"not found anywhere"` in the message. The first result is added with
  a new id and borrowed to the user, returning the book dict.

`handle_prompt(user_id, route, catalog=None)` routes `route` dicts with
`"tool"` (`"borrow_book"`, `"acquire_book"`, `"return_book"`), `"args"`
(`book_ref` for borrow/return, `title` for acquire), and optional `"prompt"`.
It returns `{"status": ..., "book": ...}` where status is `"borrowed"`,
`"acquired"`, or `"returned"`.

- Borrowing an unknown **string title** when a catalog is available falls
  back to acquiring that title through the catalog. A successful fallback
  returns status `"acquired"`. If the catalog also misses, raise a 404 whose
  message contains `"not found anywhere"`.
- Numeric missing ids, 409 conflicts, and borrows with no catalog must not
  search the catalog; re-raise the original error. The borrow fallback works
  for string refs only.
- Emit `INFO` records on logger `library.agent`:
  - `agent prompt len=<n>` where `n` is the length of `route["prompt"]` when
    it is a string, else `0`;
  - `agent decided tool=<tool>`;
  - `agent outcome tool=<tool> status=<status>` using the result status, or
    `status=error` when a `StorageError` is raised (before re-raising);
  - the fallback message `agent borrow miss, falling back to acquire`.

The verifier checks fake requester calls, rate-limiter sleeps with a fake
clock, storage state, snapshot of log records, and persisted log file lines.
