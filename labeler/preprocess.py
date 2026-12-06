"""Turn parsing, filler collapse and middle trim, so any transcript fits one request."""
import math
import re
from typing import NamedTuple

LABEL_RE = re.compile(r"^([A-Z][A-Za-z]*(?: [A-Z][A-Za-z]*){0,2}):\s*(.*)$")
SPEAKERS = {"agent": "agent", "customer": "customer"}
TAG = {"agent": "A", "customer": "C", "other": "O"}
KEEP_HEAD, KEEP_TAIL = 10, 40


class Turn(NamedTuple):
    turn: int
    speaker: str
    text: str


def parse_turns(transcript: str) -> list[Turn]:
    turns: list[list] = []
    for line in transcript.splitlines():
        line = line.strip()
        if not line:
            continue
        m = LABEL_RE.match(line)
        if m:
            turns.append([SPEAKERS.get(m.group(1).lower(), "other"), m.group(2).strip()])
        elif turns:
            turns[-1][1] = f"{turns[-1][1]} {line}".strip()
        else:
            turns.append(["other", line])
    if role_margin(turns) <= -SWAP_MARGIN:  # the labels are swapped for the whole call: read roles from the dialogue
        turns = [[SWAP.get(s, s), t] for s, t in turns]
    return [Turn(i, s, t) for i, (s, t) in enumerate(turns, 1)]


# Workbook: "Speaker labels may be imperfect; infer roles from dialogue." Scattered wrong labels are left alone (the cues
# survive 20% flipped turns); a whole call with Agent and Customer swapped is detected from what each side says.
AGENT_TALK = re.compile(r"\b(our (?:doctors?|cent(?:re|er)s?|clinics?|team|hospitals?|procedures?|protocol|facilit\w+|"
                        r"specialists?)|aster vale|calling from|consultation|appointment|we (?:have|do|provide|offer|"
                        r"perform|help|treat)|i'?ll share|whatsapp)\b", re.I)
CUSTOMER_TALK = re.compile(r"\bmy (?:pain|knees?|back|legs?|shoulders?|neck|mother|father|husband|wife|son|daughter|mom|"
                           r"dad|brother|sister|report|surgery)\b|\bi (?:have|had|am having) (?:pain|surgery)\b", re.I)
SWAP, SWAP_MARGIN = {"agent": "customer", "customer": "agent"}, 3  # all 50 workbook calls score +5 or more


def role_margin(turns) -> int:
    """How much more the Agent-labelled side talks like the clinic than the Customer-labelled side."""
    s = {"agent": 0, "customer": 0}
    for sp, text in turns:
        if sp in s:
            s[sp] += len(AGENT_TALK.findall(text)) - len(CUSTOMER_TALK.findall(text))
    return s["agent"] - s["customer"]


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / 3.5)


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def render(turns: list[Turn], max_tokens: int = 3300) -> str:
    lines, prev = [], {}
    for t in turns:
        if prev.get(t.speaker) == _norm(t.text) and lines and lines[-1][1] == t.speaker:
            continue  # same line repeated by the same speaker
        prev[t.speaker] = _norm(t.text)
        lines.append((f"[{t.turn}] {TAG[t.speaker]}: {t.text}", t.speaker))
    text = [l for l, _ in lines]
    out = "\n".join(text)
    middle = len(text) - KEEP_HEAD - KEEP_TAIL
    for k in range(1, middle + 1):  # drop a centred window of k middle lines until it fits
        if estimate_tokens(out) <= max_tokens:
            break
        lo = KEEP_HEAD + (middle - k) // 2
        out = "\n".join(text[:lo] + [f"[… {k} turns omitted …]"] + text[lo + k:])
    lines = out.split("\n")
    while estimate_tokens("\n".join(lines)) > max_tokens:  # few, long turns: halve the longest line, keeping both ends
        i = max(range(len(lines)), key=lambda j: len(lines[j]))
        line = lines[i]
        keep = len(line) // 4
        lines[i] = f"{line[:keep]} … {line[-keep:]}"
    return "\n".join(lines)
