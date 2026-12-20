"""Virtual library storage and agent prompt routing."""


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
        tool = route.get("tool")
        args = route.get("args") or {}
        if tool == "borrow_book":
            book = self.borrow_book(user_id, args["book_ref"])
            return {"status": "borrowed", "book": book}
        if tool == "acquire_book":
            book = self.acquire_book(user_id, catalog, args["title"])
            return {"status": "acquired", "book": book}
        if tool == "return_book":
            book = self.return_book(user_id, args["book_ref"])
            return {"status": "returned", "book": book}
        raise ValueError(f"unknown tool {tool!r}")
