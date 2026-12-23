from datetime import datetime

import pytest

from clinic.book import Book
from clinic.call import Call

MONDAY = datetime(2027, 1, 4, 8, 0)


@pytest.fixture
def book():
    b = Book(":memory:", clock=lambda: MONDAY, seed=False)
    yield b
    b.close()


@pytest.fixture
def events():
    return []


@pytest.fixture
def call(book, events):
    return Call(book, events.append)


@pytest.fixture
def known(book, call):
    """A call where the caller has already confirmed who they are."""
    book.add_patient("John Doe", "15551234567", "1990-05-12")
    call.identify("15551234567", "1990-05-12")
    return call
