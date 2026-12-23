"""One phone call: who the caller is, what they may do, and what the web page sees.

Every method returns a short sentence for the agent to act on. Rules are enforced here, so the
model cannot skip them: no booking without identity, and nothing but the emergency message
after a red flag.
"""

from collections.abc import Callable
from datetime import date, datetime, timedelta

from . import config
from .book import Book, BookingError, doctor_by_id, doctor_for, parse_date, parse_time
from .safety import find_red_flag

Emit = Callable[[dict], None]


def say_date(day: date) -> str:
    return f"{day:%A} {day.day} {day:%B}"


def say_time(at: datetime) -> str:
    return f"{at:%I:%M %p}".lstrip("0").replace(":00", "").lower()


def emergency_message(flag: str) -> str:
    if flag == "risk of self harm":
        return (
            f"I am really glad you told me. Please call {config.EMERGENCY_NUMBER} now, and stay with "
            "someone you trust if you can. I have marked this call as urgent for the clinic staff."
        )
    return (
        f"This could be an emergency. Please hang up and call {config.EMERGENCY_NUMBER} now, or go to the "
        "nearest emergency department. I have marked this call as urgent for the clinic staff."
    )


class Call:
    def __init__(self, book: Book, emit: Emit | None = None, caller_phone: str = ""):
        self.book = book
        self.emit = emit or (lambda event: None)
        self.caller_phone = caller_phone
        self.patient = None
        self.emergency: str | None = None
        self._failed_checks = 0
        self._last_heard = ""

    # ---------- safety ----------

    def hear(self, text: str) -> str | None:
        """Check what the caller said. Returns the emergency message the first time one is needed."""
        # Join with the previous line: speech is often cut in the middle of a sentence.
        window, self._last_heard = f"{self._last_heard} {text}", text
        flag = find_red_flag(text) or find_red_flag(window)
        return self.raise_emergency(flag, text) if flag else None

    def raise_emergency(self, flag: str, said: str) -> str | None:
        if self.emergency:
            return None
        self.emergency = flag
        self._note(f"Urgent: {flag}", f'Caller said: "{said.strip()}"', urgent=True)
        self.emit({"type": "emergency", "flag": flag})
        return emergency_message(flag)

    def report_emergency(self, said: str) -> str:
        """The model's own way to stop the call, for emergencies the keyword list does not know."""
        self.raise_emergency(find_red_flag(said) or "possible emergency", said)
        return f"Say this now and nothing else: {emergency_message(self.emergency)}"

    def _guard(self, needs_patient: bool = False) -> None:
        if self.emergency:
            raise BookingError(
                "STOP. An emergency was raised on this call. Do not book anything. "
                f"Repeat this and nothing else: {emergency_message(self.emergency)}"
            )
        if needs_patient and not self.patient:
            raise BookingError("Identity is not confirmed yet. Get phone number and date of birth first.")

    # ---------- identity ----------

    def identify(self, phone: str, dob: str) -> str:
        self._guard()
        if self._failed_checks >= config.MAX_IDENTITY_ATTEMPTS:
            return "Too many failed checks. Do not try again. Offer to take a message for the staff."
        self.patient = self.book.find_patient(phone, dob)
        if self.patient:
            self.emit({"type": "step", "text": "Identity confirmed"})
            return f"Confirmed. The caller is {self.patient['name']}."
        self._failed_checks += 1
        # The same answer for a wrong date and an unknown number, so nobody can fish for patients.
        return "No matching record. Read the details back to check them. If the caller is new, register them."

    def register(self, name: str, phone: str, dob: str) -> str:
        self._guard()
        self.patient = self.book.add_patient(name, phone, dob)
        self.emit({"type": "step", "text": "New patient registered"})
        return f"Registered {self.patient['name']}."

    # ---------- booking ----------

    def find_times(self, visit_type: str, day: str) -> str:
        self._guard()
        doctor, wanted = doctor_for(visit_type), parse_date(day)
        if wanted < self.book.clock().date():
            raise BookingError("That date has passed. Ask for a future date.")
        lead = ""
        slots = self.book.open_slots(doctor, wanted)
        if not slots:
            following = self.book.next_open_day(doctor, wanted)
            if not following:
                return f"{doctor.name} has no open times in the next {config.BOOKING_WINDOW_DAYS} days."
            lead = f"Nothing is open on {say_date(wanted)}. The next open day is {say_date(following)}. "
            wanted, slots = following, self.book.open_slots(doctor, following)
        self.emit({"type": "offer", "doctor": doctor.id, "slots": [s.isoformat() for s in slots]})
        times = ", ".join(say_time(s) for s in slots)
        return (
            f"{lead}{doctor.name} on {say_date(wanted)} ({wanted.isoformat()}): {times}. "
            "Offer two or three of these, not the whole list."
        )

    def book_visit(self, visit_type: str, day: str, at: str, reason: str) -> str:
        self._guard(needs_patient=True)
        if flag := find_red_flag(reason):
            return f"Say this now: {self.raise_emergency(flag, reason)}"
        doctor = doctor_for(visit_type)
        starts_at = datetime.combine(parse_date(day), parse_time(at))
        number = self.book.book(self.patient["id"], doctor, starts_at, reason)
        self._emit_booking("booked", number, doctor.id, starts_at)
        return f"Booked. Number {number}: {doctor.name}, {say_date(starts_at)} at {say_time(starts_at)}."

    def list_visits(self) -> str:
        self._guard(needs_patient=True)
        rows = self.book.upcoming(self.patient["id"])
        if not rows:
            return "This caller has no upcoming appointments."
        return " ".join(self._describe(r) for r in rows)

    def cancel_visit(self, number: int) -> str:
        self._guard(needs_patient=True)
        row = self.book.cancel(self.patient["id"], number)
        self._emit_booking("cancelled", number, row["doctor_id"], datetime.fromisoformat(row["starts_at"]))
        return f"Cancelled. {self._describe(row)}"

    def move_visit(self, number: int, day: str, at: str) -> str:
        self._guard(needs_patient=True)
        starts_at = datetime.combine(parse_date(day), parse_time(at))
        row = self.book.move(self.patient["id"], number, starts_at)
        self._emit_booking("cancelled", number, row["doctor_id"], datetime.fromisoformat(row["starts_at"]), quiet=True)
        self._emit_booking("moved", number, row["doctor_id"], starts_at)
        return f"Moved. Number {number} is now {say_date(starts_at)} at {say_time(starts_at)}."

    # ---------- everything else ----------

    def clinic_fact(self, topic: str) -> str:
        self._guard()
        fact = config.CLINIC_FACTS.get(topic.strip().lower())
        return fact or "Not in the approved clinic information. Offer to take a message for the staff."

    def take_message(self, topic: str, details: str) -> str:
        self._guard()
        if flag := find_red_flag(details):
            return f"Say this now: {self.raise_emergency(flag, details)}"
        self._note(topic, details)
        return "Message saved for the staff. Tell the caller that a person will read it. Do not promise a time."

    # ---------- helpers ----------

    def _describe(self, row) -> str:
        at = datetime.fromisoformat(row["starts_at"])
        return f"Number {row['id']}: {doctor_by_id(row['doctor_id']).name}, {say_date(at)} at {say_time(at)}."

    def _note(self, topic: str, details: str, urgent: bool = False) -> None:
        phone = self.patient["phone"] if self.patient else self.caller_phone
        self.book.add_note(topic, details, phone, urgent)
        self.emit({"type": "note", "topic": topic, "details": details, "urgent": urgent})

    def _emit_booking(self, kind: str, number: int, doctor_id: str, at: datetime, quiet: bool = False) -> None:
        self.emit(
            {
                "type": kind, "number": number, "doctor": doctor_id, "at": at.isoformat(), "quiet": quiet,
                "patient": self.patient["name"], "when": f"{say_date(at)} at {say_time(at)}",
            }
        )

    def snapshot(self, days: int = 14) -> dict:
        """The book as the web page may see it: which slots are taken, never by whom."""
        today = self.book.clock().date()
        dates = [today + timedelta(days=n) for n in range(days)]
        return {
            "type": "snapshot",
            "clinic": config.CLINIC_NAME,
            "doctors": [{"id": d.id, "name": d.name, "visit": d.visit_type} for d in config.DOCTORS],
            "days": [
                {
                    "date": day.isoformat(),
                    "slots": {d.id: [s.isoformat() for s in self.book.day_slots(d, day)] for d in config.DOCTORS},
                    "taken": {d.id: sorted(s.isoformat() for s in self.book.taken(d, day)) for d in config.DOCTORS},
                }
                for day in dates
                if config.OPENING_HOURS.get(day.weekday())
            ],
        }
