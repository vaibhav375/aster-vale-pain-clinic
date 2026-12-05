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
    readiness_assessable: bool
    curiosity_only: bool
    deferral_over_30_days: bool
    consultation_commitment: bool
    consultation_when: When
    callback: Callback
    vague_postponement: bool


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
    next_call_at: str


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


def parse_evidence(text: str, direct: bool) -> Evidence | EvidenceWithDirect:
    model = EvidenceWithDirect if direct else Evidence
    try:
        return model.model_validate(json.loads(text))
    except (json.JSONDecodeError, ValidationError) as e:
        raise ValueError(str(e)) from None
