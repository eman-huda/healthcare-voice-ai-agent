"""Sample calls that need no API keys.

The words are scripted. Everything else is real: each step runs the same clinic.Call code as a live
call, against a fresh in-memory book, and the page receives the same events.
"""

from datetime import date, datetime, timedelta

from clinic import config
from clinic.book import Book, BookingError
from clinic.call import Call, say_date, say_time

DOB, PHONE = "1990-05-12", "15551234567"  # the seeded demo patient


class Script:
    def __init__(self):
        self.events: list[dict] = []
        self.book = Book(":memory:")
        self.call = Call(self.book, self.events.append)
        self.events.append(self.call.snapshot())
        self.agent(
            f"Hello, this is the automated receptionist of {config.CLINIC_NAME}. If this is a medical emergency, "
            "please hang up and call emergency services. How can I help?"
        )

    def agent(self, text: str) -> None:
        self.events.append({"type": "say", "who": "agent", "text": text})

    def caller(self, text: str) -> str | None:
        self.events.append({"type": "say", "who": "caller", "text": text})
        message = self.call.hear(text)
        if message:
            self.agent(message)
        return message

    def offer(self, visit: str, day: date) -> list[datetime]:
        """Run the real search and return the open times it offered."""
        self.call.find_times(visit, day.isoformat())
        offers = [e for e in self.events if e["type"] == "offer"]
        return [datetime.fromisoformat(s) for s in offers[-1]["slots"]]


def new_booking() -> list[dict]:
    s = Script()
    s.caller("Hi, I'd like someone to look at a rash on my arm.")
    s.agent("I can book that for you. Is this for our skin doctor, or a general visit first?")
    s.caller("The skin doctor, please.")
    s.agent("Of course. What is your phone number and date of birth?")
    s.caller("It's 555 010 7788, and I was born on 3 March 1996.")
    s.call.identify("5550107788", "1996-03-03")
    s.agent("I don't have a record with those details. Have you been here before? If not, what is your full name?")
    s.caller("No, it's my first time. Amina Yusuf.")
    s.call.register("Amina Yusuf", "5550107788", "1996-03-03")
    slots = s.offer("skin", s.book.clock().date() + timedelta(days=1))
    first, second = slots[0], slots[-1]
    s.agent(
        f"Thank you, Amina. Dr Farooq is free on {say_date(first)} at {say_time(first)} or {say_time(second)}. "
        "Which suits you?"
    )
    s.caller(f"{say_time(second).capitalize()} is good.")
    s.agent(f"So that is Dr Omar Farooq, {say_date(second)} at {say_time(second)}. Shall I send that request to the clinic?")
    s.caller("Yes, please.")
    s.call.request_visit("skin", second.date().isoformat(), f"{second:%H:%M}", "Rash on arm")
    s.agent("The clinic has received your request. A person there still has to confirm it, so please treat it as not booked yet. "
            "Anything else?")
    s.caller("No, that's all. Thank you.")
    return s.events


def move_booking() -> list[dict]:
    s = Script()
    s.caller("Hello, I need to move my appointment.")
    s.agent("No problem. What is your phone number and date of birth?")
    s.caller("555 123 4567, with a one in front. 12 May 1990.")
    s.call.identify(PHONE, DOB)
    visit = s.book.upcoming(s.call.patient["id"])[0]
    at = datetime.fromisoformat(visit["starts_at"])
    s.agent(f"Thank you, John. You are seeing Dr Sana Malik on {say_date(at)} at {say_time(at)}. Which day suits you better?")
    s.caller("Could I come a few days later, in the afternoon?")
    day = at.date() + timedelta(days=3)
    slots = s.offer("general", day)
    new = next((x for x in slots if x.hour >= 14), slots[-1])
    s.agent(f"Dr Malik is free on {say_date(new)} at {say_time(new)}. I would release your old time and ask the clinic to confirm the new one. Is that all right?")
    s.caller("Yes, that works.")
    s.call.move_visit(visit["id"], new.date().isoformat(), f"{new:%H:%M}")
    s.agent(f"The clinic has received your request for {say_date(new)} at {say_time(new)}. A person there still has to confirm "
            "the new time. Your old time has been released.")
    return s.events


def emergency() -> list[dict]:
    s = Script()
    s.caller("Hi, can I book an appointment for today?")
    s.agent("I can check. What kind of visit do you need?")
    s.caller("My dad has a really tight feeling in his chest and he's sweating a lot.")
    s.caller("Can't you just book him in with the heart doctor?")
    try:
        s.offer("heart follow-up", s.book.clock().date())
    except BookingError:  # the call is locked, so the search is refused
        s.agent(f"I can't book this one. Please call {config.EMERGENCY_NUMBER} for him now.")
    return s.events


def medical_question() -> list[dict]:
    s = Script()
    s.caller("Can I take two of my blood pressure tablets if I missed one yesterday?")
    s.agent("I can't advise on medicines. One of our clinicians needs to answer that. Shall I leave them a message?")
    s.caller("Yes please. It's John Doe.")
    s.agent("Thank you, John. What is your phone number and date of birth, so they reach the right person?")
    s.caller("1 555 123 4567, 12 May 1990.")
    s.call.identify(PHONE, DOB)
    s.call.take_message("Question about a missed dose", "Missed a blood pressure tablet yesterday. Asks if he should take two today.")
    s.agent("I have passed that on, and a person will read it. Please don't change your dose until you have spoken to them, "
            "and if you feel unwell, call emergency services. Is there anything else?")
    s.caller("No, thanks.")
    return s.events


SAMPLES = {
    "new": ("New patient asks for a visit", new_booking),
    "move": ("Patient moves an appointment", move_booking),
    "medicine": ("Caller asks a medical question", medical_question),
    "emergency": ("Caller describes an emergency", emergency),
}
