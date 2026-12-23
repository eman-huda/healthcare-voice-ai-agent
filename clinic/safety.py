"""Red flag detection.

This is plain code on purpose. The language model is also told to stop on emergencies, but a
prompt can fail silently and cannot be unit tested. This check runs on every transcript.

It is a keyword check, not a medical assessment. It prefers a false alarm to a miss, and it
will still miss things. A real clinic must review and own this list.
"""

import re

_RED_FLAGS: dict[str, str] = {
    "chest pain": r"chest (?:is |feels? )?(?:really |very )?(?:pains?|hurt\w*|tight\w*|pressure|heav\w+)"
    r"|(?:pains?|pressure|tight\w*|heaviness|hurts?|hurting) (?:\w+ ){0,3}chest|heart attack",
    "trouble breathing": r"(?:can ?no?t|can'?t|cannot|unable to|struggling to|hard to|difficult to) breathe?"
    r"|(?:trouble|difficulty|problems?) breathing|not breathing|short(?:ness)? of breath|chok(?:ing|ed)",
    "possible stroke": r"\bstroke\b|(?:face|mouth) (?:is |has )?(?:droop\w*|numb)"
    r"|slurr\w+ (?:my |his |her )?(?:speech|words)|(?:speech|words) (?:is |are )?slurr\w+"
    r"|(?:arm|leg|one side) (?:\w+ ){0,3}(?:gone |went |is )(?:numb|weak)|sudden(?:ly)? (?:numb\w*|weak\w*|blind)",
    "heavy bleeding": r"(?:won'?t|will not|doesn'?t|can'?t) stop (?:the )?bleeding|bleeding (?:heavily|badly|a lot|won'?t stop)"
    r"|(?:cough|vomit|throw)\w* (?:up )?blood",
    "loss of consciousness": r"unconscious|passed out|(?:won'?t|will not|can'?t) wake (?:up|him|her|them)|collapsed|unresponsive",
    "seizure": r"\bseizures?\b|convuls\w+",
    "severe allergic reaction": r"anaphyla\w+|(?:throat|tongue|lips) (?:is |are )?(?:swelling|swollen|closing)",
    "overdose or poisoning": r"overdos\w+|took too many|swallowed (?:bleach|poison|a battery|batteries)|poisoned",
    "risk of self harm": r"kill (?:myself|himself|herself)|suicid\w+|end my life|(?:hurt|harm) myself|want to die",
}
_COMPILED = {label: re.compile(rf"(?:{p})", re.I) for label, p in _RED_FLAGS.items()}

# "no chest pain", "I don't have any chest pain". Kept narrow: "no, I have chest pain" must still match.
_NEGATED = re.compile(
    r"(?:\bno|\bwithout|\bnever had|"
    r"\b(?:do not|don'?t|does not|doesn'?t|did not|didn'?t|not) (?:have|having|feel|feeling|got))"
    r"(?: any| a| more| my)?\s+$",
    re.I,
)


def find_red_flag(text: str) -> str | None:
    """Return the name of the first red flag in what the caller said, or None."""
    text = re.sub(r"\s+", " ", text.replace("\u2019", "'"))
    for label, pattern in _COMPILED.items():
        for match in pattern.finditer(text):
            if not _NEGATED.search(text[: match.start()]):
                return label
    return None
