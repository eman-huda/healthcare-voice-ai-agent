import pytest

from clinic.book import BookingError


def types(events):
    return [e["type"] for e in events]


def test_no_request_before_identity(call):
    with pytest.raises(BookingError, match="Identity"):
        call.request_visit("general", "2027-01-04", "10:00", "check-up")


def test_request_reaches_the_page(known, events):
    assert known.request_visit("general", "2027-01-04", "10:00", "check-up").startswith("Request received.")
    asked = next(e for e in events if e["type"] == "requested")
    assert (asked["doctor"], asked["at"]) == ("malik", "2027-01-04T10:00:00")


def test_wrong_birth_date_and_unknown_number_get_the_same_answer(book, call):
    book.add_patient("John Doe", "15551234567", "1990-05-12")
    assert call.identify("15551234567", "1991-05-12") == call.identify("15550000000", "1990-05-12")


def test_identity_guessing_is_stopped(book, call):
    book.add_patient("John Doe", "15551234567", "1990-05-12")
    for year in (1970, 1971, 1972):
        call.identify("15551234567", f"{year}-05-12")
    assert "Too many" in call.identify("15551234567", "1990-05-12")
    assert call.patient is None


def test_emergency_stops_every_action(known, events):
    assert "emergency" in known.hear("I have chest pain")
    for action in (
        lambda: known.request_visit("general", "2027-01-04", "10:00", "x"),
        lambda: known.find_times("general", "2027-01-04"),
        lambda: known.take_message("a", "b"),
        lambda: known.clinic_fact("hours"),
        lambda: known.list_visits(),
    ):
        with pytest.raises(BookingError, match="STOP"):
            action()
    assert "emergency" in types(events) and "requested" not in types(events)
    note = known.book.db.execute("SELECT * FROM staff_notes").fetchone()
    assert note["urgent"] == 1 and note["phone"] == "15551234567"


def test_emergency_is_announced_once(call):
    assert call.hear("I have chest pain")
    assert call.hear("my chest pain is worse") is None


def test_emergency_split_over_two_lines(call):
    assert call.hear("there is a lot of pressure in my") is None
    assert call.hear("chest right now")


def test_emergency_hidden_in_the_reason(known, events):
    assert "Say this now" in known.request_visit("heart follow-up", "2027-01-05", "10:00", "severe chest pain")
    assert "requested" not in types(events)


def test_full_day_leads_to_the_next_open_day(call):
    answer = call.find_times("skin", "2027-01-05")  # Dr Farooq does not work on Tuesday
    assert "Nothing is open on Tuesday 5 January" in answer and "Wednesday 6 January" in answer


def test_unknown_fact_is_not_invented(call):
    assert "Not in the approved" in call.clinic_fact("do you treat cancer")


def test_the_page_never_learns_who_holds_other_appointments(known):
    known.request_visit("general", "2027-01-04", "10:00", "private reason")
    snapshot = str(known.snapshot())
    assert "John" not in snapshot and "private" not in snapshot
