"""The appointment book: SQLite storage plus the rules that protect it."""

import random
import re
import sqlite3
from datetime import date, datetime, time, timedelta

from . import config
from .config import DOCTORS, Doctor

_SCHEMA = """
CREATE TABLE IF NOT EXISTS patients (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT NOT NULL, dob TEXT NOT NULL,
    UNIQUE (phone, dob)
);
CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY, doctor_id TEXT NOT NULL, starts_at TEXT NOT NULL,
    patient_id INTEGER REFERENCES patients(id), reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'booked' CHECK (status IN ('booked', 'cancelled'))
);
-- The database itself refuses a double booking, even if two calls book at the same moment.
CREATE UNIQUE INDEX IF NOT EXISTS one_booking_per_slot
    ON appointments (doctor_id, starts_at) WHERE status = 'booked';
CREATE TABLE IF NOT EXISTS staff_notes (
    id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, urgent INTEGER NOT NULL,
    topic TEXT NOT NULL, details TEXT NOT NULL, phone TEXT NOT NULL DEFAULT ''
);
"""


class BookingError(Exception):
    """A rule was broken. The message is safe to pass to the agent."""


def normalise_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", raw)
    if not 7 <= len(digits) <= 15:
        raise BookingError("That phone number does not look complete. Ask for it again, digit by digit.")
    return digits


def parse_date(raw: str) -> date:
    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        raise BookingError("Dates must be YYYY-MM-DD.") from None


def parse_time(raw: str) -> time:
    text = raw.strip().upper().replace(".", "")
    for fmt in ("%H:%M", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"):
        try:
            return datetime.strptime(text, fmt).time()
        except ValueError:
            continue
    raise BookingError("Times must look like 14:30.")


def doctor_for(visit_type: str) -> Doctor:
    for doctor in DOCTORS:
        if doctor.visit_type == visit_type.strip().lower():
            return doctor
    raise BookingError(f"Visit type must be one of: {', '.join(config.VISIT_TYPES)}.")


def doctor_by_id(doctor_id: str) -> Doctor:
    return next(d for d in DOCTORS if d.id == doctor_id)


class Book:
    def __init__(self, path: str | None = None, clock=config.now, seed: bool = True):
        self.clock = clock
        self.db = sqlite3.connect(path or config.DB_PATH, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(_SCHEMA)
        if seed and not self.db.execute("SELECT 1 FROM patients LIMIT 1").fetchone():
            self._seed()

    def close(self) -> None:
        self.db.close()

    # ---------- slots ----------

    def day_slots(self, doctor: Doctor, day: date) -> list[datetime]:
        """Every slot the doctor works that day, taken or not."""
        if day.weekday() not in doctor.days:
            return []
        slots, step = [], timedelta(minutes=config.SLOT_MINUTES)
        for opens, closes in config.OPENING_HOURS.get(day.weekday(), []):
            at = datetime.combine(day, time.fromisoformat(opens))
            end = datetime.combine(day, time.fromisoformat(closes))
            while at + step <= end:
                slots.append(at)
                at += step
        return slots

    def taken(self, doctor: Doctor, day: date) -> set[datetime]:
        rows = self.db.execute(
            "SELECT starts_at FROM appointments WHERE doctor_id = ? AND status = 'booked' AND starts_at LIKE ?",
            (doctor.id, f"{day.isoformat()}T%"),
        )
        return {datetime.fromisoformat(r["starts_at"]) for r in rows}

    def open_slots(self, doctor: Doctor, day: date) -> list[datetime]:
        now = self.clock()
        if day > now.date() + timedelta(days=config.BOOKING_WINDOW_DAYS):
            return []
        taken = self.taken(doctor, day)
        return [s for s in self.day_slots(doctor, day) if s > now and s not in taken]

    def next_open_day(self, doctor: Doctor, after: date) -> date | None:
        for offset in range(1, config.BOOKING_WINDOW_DAYS + 1):
            day = after + timedelta(days=offset)
            if self.open_slots(doctor, day):
                return day
        return None

    # ---------- patients ----------

    def find_patient(self, phone: str, dob: str) -> sqlite3.Row | None:
        return self.db.execute(
            "SELECT * FROM patients WHERE phone = ? AND dob = ?",
            (normalise_phone(phone), parse_date(dob).isoformat()),
        ).fetchone()

    def add_patient(self, name: str, phone: str, dob: str) -> sqlite3.Row:
        born = parse_date(dob)
        if not name.strip():
            raise BookingError("A name is needed.")
        if not date(1900, 1, 1) <= born <= self.clock().date():
            raise BookingError("That date of birth is not possible. Ask for it again.")
        try:
            with self.db:
                self.db.execute(
                    "INSERT INTO patients (name, phone, dob) VALUES (?, ?, ?)",
                    (name.strip(), normalise_phone(phone), born.isoformat()),
                )
        except sqlite3.IntegrityError:
            raise BookingError("These details already have a record. Use the identity check instead.") from None
        return self.find_patient(phone, dob)

    # ---------- appointments ----------

    def _check_open(self, doctor: Doctor, starts_at: datetime) -> None:
        if starts_at not in self.open_slots(doctor, starts_at.date()):
            raise BookingError("That time is not open. Offer one of the open times instead.")

    def book(self, patient_id: int, doctor: Doctor, starts_at: datetime, reason: str = "") -> int:
        self._check_open(doctor, starts_at)
        try:
            with self.db:
                return self.db.execute(
                    "INSERT INTO appointments (doctor_id, starts_at, patient_id, reason) VALUES (?, ?, ?, ?)",
                    (doctor.id, starts_at.isoformat(), patient_id, reason.strip()),
                ).lastrowid
        except sqlite3.IntegrityError:
            raise BookingError("Someone else has just taken that time. Offer another.") from None

    def upcoming(self, patient_id: int) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM appointments WHERE patient_id = ? AND status = 'booked' AND starts_at > ? ORDER BY starts_at",
            (patient_id, self.clock().isoformat()),
        ).fetchall()

    def _owned(self, patient_id: int, appointment_id: int) -> sqlite3.Row:
        for row in self.upcoming(patient_id):
            if row["id"] == appointment_id:
                return row
        raise BookingError("This caller has no upcoming appointment with that number.")

    def cancel(self, patient_id: int, appointment_id: int) -> sqlite3.Row:
        row = self._owned(patient_id, appointment_id)
        with self.db:
            self.db.execute("UPDATE appointments SET status = 'cancelled' WHERE id = ?", (appointment_id,))
        return row

    def move(self, patient_id: int, appointment_id: int, starts_at: datetime) -> sqlite3.Row:
        """Move in one step, so a failed move never loses the original booking."""
        row = self._owned(patient_id, appointment_id)
        self._check_open(doctor_by_id(row["doctor_id"]), starts_at)
        try:
            with self.db:
                self.db.execute(
                    "UPDATE appointments SET starts_at = ? WHERE id = ?", (starts_at.isoformat(), appointment_id)
                )
        except sqlite3.IntegrityError:
            raise BookingError("Someone else has just taken that time. Offer another.") from None
        return row

    # ---------- staff ----------

    def add_note(self, topic: str, details: str, phone: str = "", urgent: bool = False) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO staff_notes (created_at, urgent, topic, details, phone) VALUES (?, ?, ?, ?, ?)",
                (self.clock().isoformat(), int(urgent), topic, details, phone),
            )

    # ---------- demo data ----------

    def _seed(self) -> None:
        """One known patient and a partly full book, so a demo does not start empty."""
        rng = random.Random(7)
        today = self.clock().date()
        patient = self.add_patient("John Doe", "+1 555 123 4567", "1990-05-12")
        with self.db:
            for offset in range(0, 21):
                day = today + timedelta(days=offset)
                for doctor in DOCTORS:
                    for slot in self.day_slots(doctor, day):
                        if rng.random() < 0.4:
                            self.db.execute(
                                "INSERT INTO appointments (doctor_id, starts_at) VALUES (?, ?)",
                                (doctor.id, slot.isoformat()),
                            )
        doctor = DOCTORS[0]
        day = self.next_open_day(doctor, today + timedelta(days=1))
        self.book(patient["id"], doctor, self.open_slots(doctor, day)[0], "Check-up")
