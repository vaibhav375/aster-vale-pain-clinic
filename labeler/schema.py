"""Evidence the model returns. Every field is required; ints use -1 and quotes use "" for "not stated"."""
import copy
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Cite(_M):
    quote: str
    turn: int


class When(_M):
    day_ref: Literal["today", "tomorrow", "day_after", "next_month", "none"]
    weekday: Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun", "none"]
    week_qualifier: Literal["this", "next", "none"]
    day_of_month: int
    month: int
    hour: int
    minute: int
    am_pm: Literal["am", "pm", "none"]
    part_of_day: Literal["morning", "afternoon", "evening", "lunch", "none"]
    relative_amount: int
    relative_unit: Literal["minutes", "hours", "days", "weeks", "months", "none"]


class Appointment(_M):
    confirmed: bool
    mode: Literal["clinic_visit", "online_consultation", "rescheduled"]
    cite: Cite


class Callback(_M):
    status: Literal["agreed", "amended", "cancelled", "none"]
    proposer: Literal["agent", "customer", "none"]
    acknowledged: bool
    kind: Literal["callback", "visit_plan", "info_send", "none"]
    conditional: bool
    after_unresolved_event: bool
    cite: Cite
    when: When


BLOCKERS = ("family_discussion", "cost_concern", "travel_constraint", "current_treatment", "treatment_concern")
Blocker = Literal["family_discussion", "cost_concern", "travel_constraint", "current_treatment", "treatment_concern"]


class Reason(_M):
    blocker: Blocker
    turn: int  # last customer turn that raises it
    status: Literal["open", "answered", "dropped"]
    called_main: bool


class Evidence(_M):
    invalid_reasons: list[Literal["wrong_contact", "no_pain_need", "outside_service_area", "policy_exclusion", "test_enquiry"]]
    invalid_cite: Cite
    refusal: Literal["none", "explicit_refusal", "do_not_contact"]
    refusal_cite: Cite
    meaningful_conversation: bool
    appointment: Appointment
    unresolved_blockers: list[Blocker]
    primary_blocker: Literal["family_discussion", "cost_concern", "travel_constraint", "current_treatment", "treatment_concern", "none"]
    blocker_cite: Cite
    next_step: Literal["specific_callback", "information_requested", "vague_deferral", "further_discussion"]
    real_need: bool
    willingness_unknown: bool  # LQ Not Assessable: the patient's willingness to consult cannot be established
    curiosity_only: bool
    deferral_over_30_days: bool
    consultation_commitment: bool
    consultation_when: When
    callback: Callback
    vague_postponement: bool
    reasons: list[Reason] = []  # v8+: the blocker timeline; unresolved_blockers / primary_blocker are derived from it


class DirectLabels(_M):
    disposition: Literal["Appointment Scheduled", "Follow-up Required", "Not Interested", "Invalid Lead", "Unable to Assess"]
    sub_disposition: Literal[
        "Clinic Visit", "Online Consultation", "Rescheduled",
        "Specific Callback", "Vague Deferral", "Family Discussion", "Cost Concern", "Travel Constraint",
        "Current Treatment", "Treatment Concern", "Information Requested", "Further Discussion",
        "Explicit Refusal", "Do Not Contact",
        "Wrong Contact", "No Pain Need", "Outside Service Area", "Policy Exclusion", "Test Enquiry",
        "Incomplete Conversation",
    ]
    lead_quality: Literal["High", "Medium", "Low", "Not Qualified", "Not Assessable"]
    next_call_at: str | None


class EvidenceWithDirect(Evidence):
    direct_labels: DirectLabels


def _strict(node, defs):
    if isinstance(node, list):
        return [_strict(v, defs) for v in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        return _strict(copy.deepcopy(defs[node["$ref"].split("/")[-1]]), defs)
    out = {k: _strict(v, defs) for k, v in node.items() if k not in ("title", "$defs")}
    if out.get("type") == "object":
        out["additionalProperties"] = False
        out["required"] = list(out.get("properties", {}))
    return out


def strict_schema(direct: bool) -> dict:
    raw = (EvidenceWithDirect if direct else Evidence).model_json_schema()
    return {"name": "evidence", "strict": True, "schema": _strict(raw, raw.get("$defs", {}))}


_CITE = {"quote": "", "turn": -1}
_WHEN = {"day_ref": "none", "weekday": "none", "week_qualifier": "none", "day_of_month": -1, "month": -1,
         "hour": -1, "minute": -1, "am_pm": "none", "part_of_day": "none", "relative_amount": -1, "relative_unit": "none"}
# What an omitted (or null) key means. The prompt tells the model it may omit none / -1 / false / "" / [] values.
NEUTRAL = {
    "invalid_reasons": [], "invalid_cite": _CITE, "refusal": "none", "refusal_cite": _CITE,
    "meaningful_conversation": False,
    "appointment": {"confirmed": False, "mode": "clinic_visit", "cite": _CITE},
    "unresolved_blockers": [], "primary_blocker": "none", "blocker_cite": _CITE, "next_step": "further_discussion",
    "real_need": False, "willingness_unknown": False, "curiosity_only": False, "deferral_over_30_days": False,
    "consultation_commitment": False, "consultation_when": _WHEN,
    "callback": {"status": "none", "proposer": "none", "acknowledged": False, "kind": "none", "conditional": False,
                 "after_unresolved_event": False, "cite": _CITE, "when": _WHEN},
    "vague_postponement": False, "reasons": [],
}
_REASON = {"turn": -1, "status": "open", "called_main": False}


def blockers_from_reasons(reasons: list[dict]) -> tuple[list[str], str]:
    """D4/SUB: the final stated main unresolved blocker. Open reasons only; one the customer calls the main reason wins,
    else the one raised last; equal turns fall back to the workbook tie-break order (BLOCKERS order)."""
    open_ = [r for r in reasons if r["status"] == "open" and r["blocker"] in BLOCKERS]
    if not open_:
        return [], "none"
    last = {}
    for r in open_:
        b = r["blocker"]
        last[b] = max(last.get(b, (-2, False)), (r["turn"], r["called_main"]))
    order = sorted(last, key=lambda b: (last[b][0], -BLOCKERS.index(b)))
    main = [b for b in order if last[b][1]]
    return order, (main or order)[-1]


_WEEKDAY = {"monday": "mon", "tuesday": "tue", "wednesday": "wed", "thursday": "thu", "friday": "fri",
            "saturday": "sat", "sunday": "sun"}


def _norm_codes(node, key=""):
    """Codes in any case or as full weekday names ("Sunday") are read as the schema's codes; quotes are left alone."""
    if isinstance(node, dict):
        return {k: v if k in ("quote", "direct_labels") else _norm_codes(v, k) for k, v in node.items()}
    if isinstance(node, list):
        return [_norm_codes(v, key) for v in node]
    if isinstance(node, str):
        code = node.strip().lower()
        return _WEEKDAY.get(code, code) if key == "weekday" else code
    return node


def _unwrap_turns(node):
    """A cite's turn sent as [n] or [] (quote evidence only, never a label input) becomes n or -1."""
    if isinstance(node, dict):
        if isinstance(node.get("turn"), list) and "quote" in node:
            t = node["turn"]
            node = {**node, "turn": t[0] if t and isinstance(t[0], int) else -1}
        return {k: _unwrap_turns(v) for k, v in node.items()}
    return node


def _fill(value, neutral):
    if value is None:
        return copy.deepcopy(neutral)
    if isinstance(neutral, dict) and isinstance(value, dict):
        return {**{k: _fill(value.get(k), v) for k, v in neutral.items()},
                **{k: v for k, v in value.items() if k not in neutral}}  # unknown keys kept, so extra="forbid" still catches them
    return value


def parse_evidence(text: str, direct: bool) -> Evidence | EvidenceWithDirect:
    model = EvidenceWithDirect if direct else Evidence
    try:
        data = json.loads(text)
        if data == {}:
            raise ValueError("empty JSON object")
        if isinstance(data, dict):
            # Invented quote keys carry no label evidence; any other unknown key still fails validation.
            data = {k: v for k, v in data.items() if k in NEUTRAL or k == "direct_labels" or not k.endswith("_cite")}
            data.pop("readiness_assessable", None)  # v9 and earlier: replaced by willingness_unknown (its omission meant "not assessable")
            data = _fill(_unwrap_turns(_norm_codes(data)), NEUTRAL)
            if isinstance(data["reasons"], list) and data["reasons"]:  # no timeline (v7 and earlier, or none): keep the fields
                data["reasons"] = [{**_REASON, **r} if isinstance(r, dict) else r for r in data["reasons"]]
                if all(isinstance(r, dict) and "blocker" in r for r in data["reasons"]):
                    data["unresolved_blockers"], data["primary_blocker"] = blockers_from_reasons(data["reasons"])
        return model.model_validate(data)
    except (json.JSONDecodeError, ValidationError) as e:
        raise ValueError(str(e)) from None
