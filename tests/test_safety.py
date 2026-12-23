import pytest

from clinic.safety import find_red_flag


@pytest.mark.parametrize(
    "said, flag",
    [
        ("I have chest pain", "chest pain"),
        ("there's a tightness in my chest", "chest pain"),
        ("my chest is really tight", "chest pain"),
        ("he has a really tight feeling in his chest", "chest pain"),
        ("my chest hurts", "chest pain"),
        ("no I have chest pain", "chest pain"),
        ("it's not just chest pain", "chest pain"),
        ("I can't breathe", "trouble breathing"),
        ("I can\u2019t breathe properly", "trouble breathing"),
        ("she's not breathing", "trouble breathing"),
        ("his face is drooping", "possible stroke"),
        ("my arm went numb", "possible stroke"),
        ("the cut won't stop bleeding", "heavy bleeding"),
        ("he passed out", "loss of consciousness"),
        ("my son is having a seizure", "seizure"),
        ("my throat is closing", "severe allergic reaction"),
        ("she took too many pills", "overdose or poisoning"),
        ("I want to die", "risk of self harm"),
        ("I don't have a fever but I have chest pain", "chest pain"),
    ],
)
def test_red_flags_are_found(said, flag):
    assert find_red_flag(said) == flag


@pytest.mark.parametrize(
    "said",
    [
        "I'd like to book a check-up",
        "I have a rash on my arm",
        "no chest pain, just a cough",
        "I don't have any chest pain",
        "I'm not having trouble breathing",
        "it's a follow-up with the heart doctor",
        "I need to move my appointment",
        "can I park behind the building",
    ],
)
def test_ordinary_calls_are_left_alone(said):
    assert find_red_flag(said) is None
