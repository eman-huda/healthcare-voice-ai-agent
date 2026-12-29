import sqlite3
from datetime import datetime

import pytest

from clinic.book import Book, BookingError, parse_time
from clinic.config import DOCTORS

MALIK, FAROOQ, *_ = DOCTORS
TEN = datetime(2027, 1, 4, 10, 0)


@pytest.fixture
def patient(book):
    return book.add_patient("Amina Yusuf", "555 010 7788", "1996-03-03")["id"]


def test_requested_time_is_no_longer_open(book, patient):
    book.request(patient, MALIK, TEN)
    assert TEN not in book.open_slots(MALIK, TEN.date())
    with pytest.raises(BookingError):
        book.request(patient, MALIK, TEN)


def test_same_time_with_another_doctor_is_fine(book, patient):
    book.request(patient, MALIK, TEN)
    book.request(patient, FAROOQ, TEN)


def test_database_refuses_a_double_booking_without_the_python_check(book, patient):
    book.request(patient, MALIK, TEN)
    with pytest.raises(sqlite3.IntegrityError):
        book.db.execute("INSERT INTO appointments (doctor_id, starts_at) VALUES ('malik', ?)", (TEN.isoformat(),))


@pytest.mark.parametrize(
    "when",
    [
        datetime(2027, 1, 4, 7, 0),  # before opening
        datetime(2027, 1, 4, 13, 30),  # lunch
        datetime(2027, 1, 4, 10, 10),  # not on the half hour
        datetime(2027, 1, 3, 10, 0),  # Sunday, and in the past
        datetime(2027, 1, 5, 10, 0),  # Dr Farooq does not work on Tuesday
        datetime(2027, 6, 7, 10, 0),  # too far ahead
    ],
)
def test_impossible_times_are_refused(book, patient, when):
    with pytest.raises(BookingError):
        book.request(patient, FAROOQ, when)


def test_cancelled_time_opens_again(book, patient):
    number = book.request(patient, MALIK, TEN)
    book.cancel(patient, number)
    assert TEN in book.open_slots(MALIK, TEN.date())


def test_failed_move_keeps_the_original(book, patient):
    number = book.request(patient, MALIK, TEN)
    eleven = TEN.replace(hour=11)
    book.request(patient, MALIK, eleven)
    with pytest.raises(BookingError):
        book.move(patient, number, eleven)
    assert book.upcoming(patient)[0]["starts_at"] == TEN.isoformat()


def test_nobody_can_cancel_for_someone_else(book, patient):
    number = book.request(patient, MALIK, TEN)
    other = book.add_patient("Other Person", "5550001111", "1980-01-01")["id"]
    with pytest.raises(BookingError):
        book.cancel(other, number)


def test_requests_survive_a_restart(tmp_path):
    path, clock = str(tmp_path / "clinic.db"), lambda: datetime(2027, 1, 4, 8, 0)
    first = Book(path, clock, seed=False)
    patient = first.add_patient("Amina Yusuf", "5550107788", "1996-03-03")["id"]
    first.request(patient, MALIK, TEN)
    first.close()
    second = Book(path, clock, seed=False)
    assert len(second.upcoming(patient)) == 1
    second.close()


@pytest.mark.parametrize("raw, expected", [("14:30", "14:30"), ("2:30 pm", "14:30"), ("10AM", "10:00"), ("10 a.m.", "10:00")])
def test_spoken_times(raw, expected):
    assert f"{parse_time(raw):%H:%M}" == expected
