"""A request belongs to a named person until that person answers it."""

import sqlite3
from datetime import datetime, timedelta

import pytest

from clinic import config, notify, staff
from clinic.book import Book, BookingError
from clinic.call import Call
from clinic.config import DOCTORS

MALIK = DOCTORS[0]
TEN = datetime(2027, 1, 4, 10, 0)


@pytest.fixture
def waiting(known):
    known.request_visit("general", "2027-01-04", "10:00", "private reason")
    return known


def number(book):
    return book.waiting()[0]["id"]


def test_the_agent_is_told_it_is_not_confirmed(known):
    answer = known.request_visit("general", "2027-01-04", "10:00", "check-up")
    assert "Request received" in answer and "NOT confirmed" in answer and "Booked" not in answer


def test_every_request_has_an_owner_and_a_deadline(waiting, book, events):
    row = book.waiting()[0]
    assert (row["status"], row["owner"], row["respond_by"]) == ("received", MALIK.owner, "2027-01-04T10:00:00")
    assert next(e for e in events if e["type"] == "requested")["owner"] == MALIK.owner


def test_confirmed_request_is_reported_to_the_caller(waiting, book):
    assert "waiting for the clinic" in waiting.list_visits()
    staff.decide(book, number(book), True, "Nadia")
    assert "confirmed by the clinic" in waiting.list_visits()
    assert book.waiting() == []


def test_declined_request_frees_the_time_and_is_reported(waiting, book):
    staff.decide(book, number(book), False, "Nadia")
    assert TEN in book.open_slots(MALIK, TEN.date())
    assert "declined" in waiting.list_visits()


def test_a_request_is_decided_once_and_by_someone(waiting, book):
    n = number(book)
    with pytest.raises(BookingError):
        book.decide(n, True, " ")
    book.decide(n, True, "Nadia")
    with pytest.raises(BookingError):
        book.decide(n, False, "Bilal")


def test_moving_a_confirmed_visit_needs_confirmation_again(waiting, book):
    n = number(book)
    book.decide(n, True, "Nadia")
    assert "NOT confirmed" in waiting.move_visit(n, "2027-01-04", "15:00")
    assert book.get(n)["status"] == "received" and book.get(n)["decided_by"] == ""


@pytest.mark.parametrize(
    "asked, answer_by",
    [
        (datetime(2027, 1, 4, 9, 30), datetime(2027, 1, 4, 10, 30)),
        (datetime(2027, 1, 4, 12, 30), datetime(2027, 1, 4, 14, 30)),  # lunch does not count
        (datetime(2027, 1, 4, 16, 30), datetime(2027, 1, 5, 9, 30)),  # nor does the night
        (datetime(2027, 1, 9, 20, 0), datetime(2027, 1, 11, 10, 0)),  # nor does Sunday
    ],
)
def test_deadline_counts_opening_hours(asked, answer_by):
    book = Book(":memory:", clock=lambda: asked, seed=False)
    assert book._respond_by(asked + timedelta(days=20)) == answer_by.isoformat()


def test_late_request_goes_to_the_backup_once(waiting, book):
    sent = []
    tell = lambda text: sent.append(text) or True
    assert staff.escalate(book, tell) == 0
    book.clock = lambda: TEN + timedelta(minutes=1)
    assert staff.escalate(book, lambda text: False) == 0  # the message failed, so it is tried again
    assert staff.escalate(book, tell) == 1
    assert staff.escalate(book, tell) == 0
    assert len(sent) == 1 and config.BACKUP_OWNER in sent[0]
    assert book.waiting()[0]["owner"] == config.BACKUP_OWNER


def test_owner_is_notified_without_private_details(book):
    sent = []
    book.add_patient("John Doe", "15551234567", "1990-05-12")
    call = Call(book, notify=sent.append)
    call.identify("15551234567", "1990-05-12")
    call.request_visit("general", "2027-01-04", "10:00", "private reason")
    assert MALIK.owner in sent[0] and "Dr Sana Malik" in sent[0]
    assert not any(secret in sent[0] for secret in ("John", "5551234567", "private"))


def test_unreachable_webhook_does_not_break_the_call(monkeypatch):
    monkeypatch.setattr(config, "STAFF_WEBHOOK_URL", "http://127.0.0.1:9/")
    assert notify.send("hello") is False


def test_old_database_is_upgraded(tmp_path):
    path = str(tmp_path / "clinic.db")
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE patients (id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT NOT NULL, dob TEXT NOT NULL, UNIQUE (phone, dob));
        CREATE TABLE appointments (id INTEGER PRIMARY KEY, doctor_id TEXT NOT NULL, starts_at TEXT NOT NULL,
            patient_id INTEGER REFERENCES patients(id), reason TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'booked' CHECK (status IN ('booked', 'cancelled')));
        CREATE UNIQUE INDEX one_booking_per_slot ON appointments (doctor_id, starts_at) WHERE status = 'booked';
        INSERT INTO patients VALUES (1, 'John Doe', '15551234567', '1990-05-12');
        INSERT INTO appointments (doctor_id, starts_at, patient_id) VALUES ('malik', '2027-01-04T10:00:00', 1);
        INSERT INTO appointments (doctor_id, starts_at) VALUES ('malik', '2027-01-04T11:00:00');
    """)
    old.close()
    for _ in range(2):  # opening it again changes nothing
        book = Book(path, clock=lambda: datetime(2027, 1, 4, 8, 0))
        assert [r["owner"] for r in book.waiting()] == [MALIK.owner]
        assert len(book.taken(MALIK, TEN.date())) == 2
        book.close()
