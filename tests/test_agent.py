"""Checks the wiring between LiveKit events and the clinic rules. No network, no keys."""

from types import SimpleNamespace

import pytest

from agent import Receptionist, watch_transcripts


class FakeSession:
    def __init__(self):
        self.handlers, self.interrupted, self.replies = {}, 0, []

    def on(self, name):
        return lambda handler: self.handlers.setdefault(name, handler)

    def interrupt(self, force=False):
        self.interrupted += 1

    def generate_reply(self, instructions):
        self.replies.append(instructions)


def heard(text, final=True):
    return SimpleNamespace(transcript=text, is_final=final)


def test_emergency_interrupts_the_agent(call, events):
    session = FakeSession()
    watch_transcripts(session, call)
    session.handlers["user_input_transcribed"](heard("I'd like an appointment"))
    assert session.interrupted == 0
    session.handlers["user_input_transcribed"](heard("I can't breathe"))
    assert session.interrupted == 1
    assert "call" in session.replies[0]
    assert [e["text"] for e in events if e["type"] == "say"] == ["I'd like an appointment", "I can't breathe"]


async def test_rule_breaks_go_back_to_the_model_as_text(call):
    answer = await Receptionist(call).request_visit("general", "2027-01-04", "10:00", "check-up")
    assert "Identity" in answer


@pytest.mark.parametrize("phrase", ["Never diagnose", "report_emergency", "Only clinic staff can", "Monday 04 January 2027"])
def test_instructions_carry_the_rules(call, phrase):
    assert phrase in Receptionist(call).instructions
