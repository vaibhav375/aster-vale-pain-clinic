"""Gender cues from a transcript: the agent's address, the caller's kin self-reference, the caller's name."""
import re
from dataclasses import dataclass
from typing import Literal

from gender.names import FEMALE, MALE
from labeler.preprocess import Turn


@dataclass
class Cue:
    turn: int
    speaker: str
    text: str
    kind: Literal["address", "kin", "name"]
    gender: Literal["F", "M"]
    certainty: float = 1.0


ADDR_WORD = re.compile(r"\b(ma'?am|madam|mam|sir)\b", re.I)
ADDR_TITLE = re.compile(r"\b(Mrs|Ms|Mr)\.?\s+(?=[A-Z])")  # case-sensitive, so "MS doctors" never counts
THIRD_BEFORE = re.compile(r"\b(the|that)\s+$", re.I)
THIRD_AFTER = re.compile(r"^\s+(has|is|will|was)\b", re.I)

KIN = [
    (re.compile(r"\bmy husband\b", re.I), "F"),
    (re.compile(r"\bmy wife\b", re.I), "M"),
    (re.compile(r"\bI(?: am|'m) (?:his|her|\w+'s) (wife|daughter|mother|sister)\b", re.I), "F"),
    (re.compile(r"\bI(?: am|'m) (?:his|her|\w+'s) (husband|son|father|brother)\b", re.I), "M"),
    (re.compile(r"\b(?:as a|I(?: am|'m) a)(?: single)? (mother|woman|housewife)\b", re.I), "F"),
    (re.compile(r"\b(?:as a|I(?: am|'m) a)(?: single)? (father|man)\b", re.I), "M"),
]

NAME_TOKEN = r"([A-Z][a-z]{2,})"
SELF_INTRO = re.compile(r"\b(?:my name is|myself|this is|I am|I'm)\s+" + NAME_TOKEN + r"(?!')")
TITLE_NAME = re.compile(r"\b(?:Mrs|Ms|Mr)\.?\s+" + NAME_TOKEN)
JI_NAME = re.compile(r"(?<!Dr\. )(?<!Doctor )\b" + NAME_TOKEN + r"\s+ji\b")
ASK_NAME = re.compile(r"\byour (?:good )?name\b", re.I)
PATIENT_NAME = re.compile(r"\bpatient'?s? (?:good )?name\b", re.I)
STOP = {"Speaking", "Calling", "From", "Fine", "Okay", "Sure", "Not", "Here", "There", "Going", "The", "Sir",
        "Madam", "Aster", "Vale", "Care", "Doctor", "Hello", "Yes", "Actually", "Just", "Also", "Very", "Good",
        "Telling", "Asking", "Saying", "Coming", "Talking", "Looking", "Interested", "Busy", "Out", "Sorry"}


# Common surnames that end like female first names; the ending rule must not read them ("Dev Mehta ji").
SURNAMES = {"mehta", "sharma", "gupta", "verma", "mishra", "joshi", "tiwari", "sinha", "batra", "chopra", "malhotra",
            "arora", "khanna", "bhatia", "saxena", "trivedi", "dwivedi", "chaturvedi", "pandya", "shukla", "kohli",
            "sethi", "bajaj", "dutta", "bhalla", "chawla", "ahuja", "garcha", "mukherjee", "banerjee", "chatterjee",
            "agarwal", "bansal", "goyal", "jain", "naidu", "shetty", "hegde", "kulkarni", "desai", "patel", "rana"}


def name_gender(name: str) -> tuple[str | None, float]:
    n = name.lower().split()[0] if name.split() else ""  # a full name is judged by its first name
    if n in SURNAMES:
        return None, 0
    if n in FEMALE:
        return "F", 1.0
    if n in MALE:
        return "M", 1.0
    if re.search(r"(a|i|ee|ita|ika|ya)$", n):
        return "F", 0.3  # shortcut: weak Indian-name ending rule; a proper name list would replace it
    return None, 0


def address_cues(turns: list[Turn]) -> list[Cue]:
    out = []
    for t in turns:
        if t.speaker != "agent":
            continue
        hits = [(m.start(), m.end(), "M" if m.group(1).lower() == "sir" else "F") for m in ADDR_WORD.finditer(t.text)]
        hits += [(m.start(), m.end(), "M" if m.group(1) == "Mr" else "F") for m in ADDR_TITLE.finditer(t.text)]
        for s, e, g in sorted(hits):
            if THIRD_BEFORE.search(t.text[:s]) or THIRD_AFTER.match(t.text[e:]):
                continue  # "the madam will tell you": about someone else
            out.append(Cue(t.turn, t.speaker, t.text, "address", g))
    return out


def kin_cues(turns: list[Turn]) -> list[Cue]:
    return [Cue(t.turn, t.speaker, t.text, "kin", g)
            for t in turns if t.speaker == "customer"
            for rx, g in KIN if rx.search(t.text)]


def name_cues(turns: list[Turn], name_gender=name_gender) -> list[Cue]:
    out, found = [], []
    for i, t in enumerate(turns):
        if t.speaker == "customer":
            prev = turns[i - 1] if i else None
            if prev and prev.speaker == "agent" and PATIENT_NAME.search(prev.text):
                continue  # the patient's name, not the caller's
            found += [(t, m.group(1)) for m in SELF_INTRO.finditer(t.text)]
            if prev and prev.speaker == "agent" and ASK_NAME.search(prev.text):
                m = re.search(NAME_TOKEN, t.text)
                if m:
                    found.append((t, m.group(1)))  # the caller's answer to "your good name?"
        elif t.speaker == "agent":
            found += [(t, m.group(1)) for m in TITLE_NAME.finditer(t.text)]
            found += [(t, m.group(1)) for m in JI_NAME.finditer(t.text)]
    seen = set()
    for t, name in found:
        if name in STOP or (t.turn, name) in seen:
            continue
        seen.add((t.turn, name))
        g, c = name_gender(name)
        if g:
            out.append(Cue(t.turn, t.speaker, t.text, "name", g, c))
    return out
