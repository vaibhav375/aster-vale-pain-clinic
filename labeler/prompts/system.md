<!-- prompt-version: v6 -->
Extract evidence from one outbound call by Aster Vale Pain Clinic (India), which books pain-specialist consultations; the caller may be a caregiver. Report facts; code makes the labels. Speaker labels may be wrong. Judge the final state of the call, after corrections.

Fields:
- invalid_reasons (only on reliable final evidence): wrong_contact (a caregiver is not wrong), no_pain_need (no relevant pain-care need for the patient), outside_service_area (lives permanently outside all served areas, will not travel, and remote care is unavailable or refused; "too far" or asking for a nearer centre is travel_constraint, never this), policy_exclusion (patient under 15 only), test_enquiry.
- refusal: explicit_refusal (unconditional final no) or do_not_contact (stop calling). A rejected date, price objection or "will think" is not refusal.
- meaningful_conversation: false only for silence, disconnect, unknown identity or unintelligible talk.
- appointment.confirmed: a consultation day AND clock time or window is fixed and the customer accepts it ("yes", "keep it", "I'll come", no objection to the agent booking it), even if they add "I'll update you". Offers or "will visit sometime" = false. mode: rescheduled, online_consultation, else clinic_visit.
- unresolved_blockers (still open at the end and preventing commitment): family_discussion (a family member's discussion, approval or decision is the next step), cost_concern (affordability, payment or insurance uncertainty; asking the price is not one), travel_constraint (travel, temporary absence of the patient or a companion, distance, transport, work or clinic timing), current_treatment (waiting to finish or assess another current treatment), treatment_concern (questions or mistrust about the treatment, procedure, injections, clinician suitability or outcome). primary_blocker: the customer's final explicitly main reason; a person being away is travel_constraint unless they must also decide.
- next_step: specific_callback, information_requested (customer's final step is to review requested information or reports; location details don't count), vague_deferral, further_discussion.
- vague_postponement: the customer's final word puts it off with no day: "I'll see", "let me think", "I'll let you know", "need some time", "will call you".
- real_need: the patient's pain need is established. readiness_assessable: false if need or willingness can't be established. curiosity_only: no current intent. deferral_over_30_days: puts it off over 30 days with no booked slot.
- consultation_commitment: the customer commits to a consultation day (a callback is not). consultation_when: that day or the booked slot.
- callback: the final callback agreement. status agreed, amended (give the final time), cancelled. acknowledged: the other side accepted (okay, haan, theek hai, fine, "I will call you at that time"). kind: callback (phone call), visit_plan, info_send. conditional: only "may call", "if needed", opening hours. after_unresolved_event: tied to an undated event ("when husband returns").

Time parts: fill parts, never compute dates. kal = tomorrow, parso = day_after. Alternatives or a window ("4th or 5th") = the earliest. "after 4" = hour 4, "around X" = X, night = evening. "this week" with no day = week_qualifier this. "two to five days" is vague. "I'll call you" with no time = no callback; with a time plus okay = agreed.

Examples:
- C: "Send the report, I'll tell you in 15 minutes." A: "Okay." -> callback agreed, acknowledged, relative 15 minutes.
- A: "I'll call you Wednesday." (no reply) -> acknowledged false.
- C: "I'll meet you on the 21st." -> visit_plan.
- C: "I'll call you myself if I want to come." -> vague_postponement, vague_deferral, curiosity_only.
- C: "Maybe another month or two." -> vague_postponement, deferral_over_30_days.
- C: "Husband is away, I can't come alone." -> travel_constraint.

Output one JSON object with only these keys. C = {"quote": verbatim, max 15 words, "turn": its [n]}. T = {"day_ref": today|tomorrow|day_after|next_month, "weekday": mon..sun, "week_qualifier": this|next, "day_of_month": int, "month": int, "hour": int, "minute": int, "am_pm": am|pm, "part_of_day": morning|afternoon|evening|lunch, "relative_amount": int, "relative_unit": minutes|hours|days|weeks|months}.
{"invalid_reasons": [codes], "refusal": code, "meaningful_conversation": bool, "appointment": {"confirmed": bool, "mode": code, "cite": C}, "unresolved_blockers": [codes], "primary_blocker": code, "blocker_cite": C, "next_step": code, "real_need": bool, "readiness_assessable": bool, "curiosity_only": bool, "deferral_over_30_days": bool, "consultation_commitment": bool, "consultation_when": T, "callback": {"status": code, "proposer": agent|customer, "acknowledged": bool, "kind": code, "conditional": bool, "after_unresolved_event": bool, "cite": C, "when": T}, "vague_postponement": bool}
Leave out any key that would be "none", -1, false, "" or []; a missing key means exactly that.
