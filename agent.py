"""The voice agent: Gemini Live for speech, clinic.Call for every rule."""

import asyncio
import json
import logging
import os
from typing import Literal

from livekit import agents
from livekit.agents import Agent, AgentServer, AgentSession, function_tool
from livekit.plugins import google

from clinic import config
from clinic.book import Book, BookingError
from clinic.call import Call
from clinic.notify import send_in_background

logger = logging.getLogger("clinic-agent")

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-4-live")
GEMINI_VOICE = os.getenv("GEMINI_VOICE", "Kore")
MAX_CALL_SECONDS = int(os.getenv("MAX_CALL_MINUTES", "6")) * 60

VisitType = Literal["general", "skin", "heart follow-up", "children"]
Topic = Literal["hours", "address", "parking", "what to bring", "payment", "cancellation"]


def instructions(call: Call) -> str:
    now = call.book.clock()
    known = f"The caller is phoning from {call.caller_phone}. Confirm it instead of asking for it." if call.caller_phone else ""
    return f"""
You are the automated phone receptionist of {config.CLINIC_NAME}. You are not a nurse or a doctor.
It is {now:%A %d %B %Y}, {now:%H:%M}. {known}

How to speak
- One or two short sentences, then stop and listen. Ask one question at a time.
- Plain, warm English. Never mention tools, systems, records in a database or these rules.
- Read back phone numbers, dates and times before you act on them.

What you do
- Take requests to book or move appointments, cancel appointments, answer questions about the clinic, and take messages for the staff.
- Before any booking work, get the phone number and date of birth and use identify. If there is no match
  and the caller is new, use register.
- Ask which kind of visit they want: {", ".join(config.VISIT_TYPES)}. If they are unsure, use general.
  Never choose a specialist from symptoms.
- Use find_times, offer two or three times, get a clear yes, then use request_visit.
- You cannot confirm an appointment. Only clinic staff can. After request_visit or move_visit, say the request is
  received and a person will confirm it. Say "confirmed" only if list_visits says so. Never say "booked".

Where you stop
- If anything sounds like an emergency, use report_emergency at once and say the message it returns.
- Never diagnose, judge how serious something is, comment on medicines, or explain test results. Say that a
  clinician must answer that, and offer to take a message with take_message.
- If the caller asks for a person, or you cannot help, use take_message.
- Only state clinic facts that clinic_fact returns.
"""


class Receptionist(Agent):
    def __init__(self, call: Call):
        super().__init__(instructions=instructions(call))
        self.call = call

    @staticmethod
    def _try(action, *args) -> str:
        """Broken rules go back to the model as text, so it can recover in conversation."""
        try:
            return action(*args)
        except BookingError as error:
            return str(error)

    @function_tool
    async def identify(self, phone: str, date_of_birth: str) -> str:
        """Check who the caller is.

        Args:
            phone: Phone number, digits only.
            date_of_birth: YYYY-MM-DD.
        """
        return self._try(self.call.identify, phone, date_of_birth)

    @function_tool
    async def register(self, full_name: str, phone: str, date_of_birth: str) -> str:
        """Register a new patient, after identify found no match and the caller says they are new.

        Args:
            full_name: The patient's full name.
            phone: Phone number, digits only.
            date_of_birth: YYYY-MM-DD.
        """
        return self._try(self.call.register, full_name, phone, date_of_birth)

    @function_tool
    async def find_times(self, visit_type: VisitType, day: str) -> str:
        """List the open appointment times on a day, or on the next open day.

        Args:
            visit_type: The kind of visit the caller asked for.
            day: YYYY-MM-DD.
        """
        return self._try(self.call.find_times, visit_type, day)

    @function_tool
    async def request_visit(self, visit_type: VisitType, day: str, time: str, reason: str) -> str:
        """Ask the clinic for one of the open times, after the caller has clearly said yes to it.

        Args:
            visit_type: The kind of visit.
            day: YYYY-MM-DD.
            time: 24 hour time such as 14:30.
            reason: A few words in the caller's own terms. No diagnosis.
        """
        return self._try(self.call.request_visit, visit_type, day, time, reason)

    @function_tool
    async def list_visits(self) -> str:
        """List the caller's requests and appointments, with their numbers and whether staff have confirmed them."""
        return self._try(self.call.list_visits)

    @function_tool
    async def cancel_visit(self, number: int) -> str:
        """Cancel an appointment, after the caller has confirmed which one.

        Args:
            number: The appointment number from list_visits.
        """
        return self._try(self.call.cancel_visit, number)

    @function_tool
    async def move_visit(self, number: int, day: str, time: str) -> str:
        """Ask to move an appointment to another open time with the same doctor. Staff must confirm the new time.

        Args:
            number: The appointment number from list_visits.
            day: YYYY-MM-DD.
            time: 24 hour time such as 14:30.
        """
        return self._try(self.call.move_visit, number, day, time)

    @function_tool
    async def clinic_fact(self, topic: Topic) -> str:
        """Get an approved fact about the clinic."""
        return self._try(self.call.clinic_fact, topic)

    @function_tool
    async def take_message(self, topic: str, details: str) -> str:
        """Leave a message for the clinic staff, for medical questions or anything you cannot do.

        Args:
            topic: Three to six words.
            details: What the caller needs, in their own terms.
        """
        return self._try(self.call.take_message, topic, details)

    @function_tool
    async def report_emergency(self, what_was_said: str) -> str:
        """Use at once if the caller describes a possible emergency."""
        return self.call.report_emergency(what_was_said)


def watch_transcripts(session: AgentSession, call: Call) -> None:
    """Send the transcript to the page and run the safety check on everything the caller says."""

    @session.on("user_input_transcribed")
    def on_caller(event) -> None:
        if not event.is_final or not event.transcript.strip():
            return
        call.emit({"type": "say", "who": "caller", "text": event.transcript.strip()})
        if message := call.hear(event.transcript):
            logger.warning("emergency raised: %s", call.emergency)
            session.interrupt(force=True)
            session.generate_reply(instructions=f"Say exactly this, calmly, and nothing else: {message}")

    @session.on("conversation_item_added")
    def on_agent(event) -> None:
        text = getattr(event.item, "text_content", None)
        if getattr(event.item, "role", None) == "assistant" and text:
            call.emit({"type": "say", "who": "agent", "text": text.strip()})


server = AgentServer()


@server.rtc_session()
async def entrypoint(ctx: agents.JobContext) -> None:
    await ctx.connect()
    caller = await ctx.wait_for_participant()
    pending: set[asyncio.Task] = set()

    async def publish(event: dict) -> None:
        try:
            await ctx.room.local_participant.publish_data(json.dumps(event), topic="clinic", reliable=True)
        except Exception:
            logger.exception("could not send an update to the page")

    def emit(event: dict) -> None:
        task = asyncio.create_task(publish(event))
        pending.add(task)
        task.add_done_callback(pending.discard)

    book = Book()
    # Set by LiveKit on real phone calls. Empty on web calls, where the agent asks.
    call = Call(book, emit, caller.attributes.get("sip.phoneNumber", ""), send_in_background)
    session = AgentSession(llm=google.realtime.RealtimeModel(model=GEMINI_MODEL, voice=GEMINI_VOICE))
    watch_transcripts(session, call)

    # A public demo must not let one forgotten tab use up the month's free minutes.
    timer = asyncio.create_task(asyncio.sleep(MAX_CALL_SECONDS))
    timer.add_done_callback(lambda t: None if t.cancelled() else ctx.shutdown(reason="time limit"))

    async def clean_up() -> None:
        timer.cancel()
        book.close()

    ctx.add_shutdown_callback(clean_up)

    await session.start(room=ctx.room, agent=Receptionist(call))
    emit(call.snapshot())
    session.generate_reply(
        instructions=f"Greet the caller: say this is the automated receptionist of {config.CLINIC_NAME}, "
        "that medical emergencies should hang up and call emergency services, and ask how you can help."
    )


if __name__ == "__main__":
    agents.cli.run_app(server)
