"""Everything a real clinic would change lives here or in .env."""

import os
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()

CLINIC_NAME = os.getenv("CLINIC_NAME", "Harbour Street Clinic")
TIMEZONE = ZoneInfo(os.getenv("CLINIC_TIMEZONE", "Asia/Karachi"))
EMERGENCY_NUMBER = os.getenv("EMERGENCY_NUMBER", "your local emergency number")
DB_PATH = os.getenv("CLINIC_DB", "clinic.db")

SLOT_MINUTES = 30
BOOKING_WINDOW_DAYS = 60
MAX_IDENTITY_ATTEMPTS = 3

# weekday (Monday is 0) -> opening blocks
OPENING_HOURS: dict[int, list[tuple[str, str]]] = {
    **{day: [("09:00", "13:00"), ("14:00", "17:00")] for day in range(5)},
    5: [("09:00", "13:00")],
}


@dataclass(frozen=True)
class Doctor:
    id: str
    name: str
    visit_type: str
    days: tuple[int, ...]


# Fictional doctors. The caller picks a visit type; the agent never picks one from symptoms.
DOCTORS = (
    Doctor("malik", "Dr Sana Malik", "general", (0, 1, 2, 3, 4, 5)),
    Doctor("farooq", "Dr Omar Farooq", "skin", (0, 2, 4)),
    Doctor("haddad", "Dr Leila Haddad", "heart follow-up", (1, 3)),
    Doctor("reyes", "Dr Daniel Reyes", "children", (0, 1, 2, 3, 4)),
)
VISIT_TYPES = tuple(d.visit_type for d in DOCTORS)

# The only facts the agent may state about the clinic.
CLINIC_FACTS = {
    "hours": "Monday to Friday 9 am to 1 pm and 2 pm to 5 pm, Saturday 9 am to 1 pm, closed Sunday.",
    "address": "12 Harbour Street, ground floor. The entrance has a ramp.",
    "parking": "Free parking behind the building for up to two hours.",
    "what to bring": "A photo ID, your insurance card if you have one, and a list of current medicines.",
    "payment": "Card or cash at the front desk. Staff can answer questions about insurance cover.",
    "cancellation": "Appointments can be cancelled or moved by phone at no charge.",
}


def now() -> datetime:
    """Current clinic time, without tzinfo, because the whole book is in clinic time."""
    return datetime.now(TIMEZONE).replace(tzinfo=None, second=0, microsecond=0)
