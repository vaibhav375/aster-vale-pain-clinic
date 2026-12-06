import pytest
import json

from gender.cues import name_gender
from gender.score import score_call

_RECS = {json.loads(l)["transcript_id"]: json.loads(l)["transcript"] for l in open("data/input_50.jsonl")}


def call(tid):
    return _RECS[tid]


def test_customer_side_sir_ignored():
    r = score_call("Agent: Yes ma'am.\nCustomer: Sir, sir, sir.\nAgent: Okay ma'am.\nAgent: Thank you ma'am.")
    assert r["caller_gender"] == "Female"
def test_third_person_madam_ignored():
    assert score_call("Agent: The madam will tell you the charges.\nCustomer: Okay.")["caller_gender"] == "Unknown"
def test_patient_name_skipped():
    r = score_call("Agent: What is the patient's good name?\nCustomer: Meera.\nAgent: Okay.")
    assert r["caller_gender"] == "Unknown" and r["reason"] == "no gender cue"
def test_kin_self_reference():    assert score_call("Customer: I will ask my husband first.\nAgent: Okay.")["caller_gender"] == "Female"
def test_conflict_is_unknown():
    r = score_call("Agent: Sir.\nAgent: Sir.\nAgent: Sir.\nCustomer: I will ask my husband.\nAgent: Okay sir.")
    assert r["caller_gender"] == "Unknown" and r["reason"] == "conflicting cues"
def test_avt001_female_high():    r = score_call(call("AVT-001")); assert (r["caller_gender"], r["confidence"]) == ("Female", "high")
def test_avt039_name_only():      r = score_call(call("AVT-039")); assert r["caller_gender"] == "Male" and any(e["cue"] == "name" for e in r["evidence"])
def test_avt015_male():           r = score_call(call("AVT-015")); assert r["caller_gender"] == "Male" and not any("the madam" in e["text"].lower() for e in r["evidence"])
def test_avt042_single_sir_low(): r = score_call(call("AVT-042")); assert (r["caller_gender"], r["confidence"]) == ("Male", "low")
def test_avt002_one_slip_male():  assert score_call(call("AVT-002"))["caller_gender"] == "Male"
def test_avt008_mixed():          assert score_call(call("AVT-008"))["mixed_call"] is True


def test_name_table_then_letter_model():
    assert name_gender("Pooja") == ("F", 1.0) and name_gender("rahul") == ("M", 1.0)
    assert name_gender("Ravi") == ("M", 1.0)               # ends in -i; the old ending rule called it female
    assert name_gender("Dev") == ("M", 0.5)                # 84% male in the table: a weaker cue
    assert name_gender("Vishmita") == ("F", 0.3) and name_gender("Xyzon") == (None, 0)   # in neither: letter model


def test_hand_list_covers_names_the_table_lacks_or_mixes():
    assert name_gender("Zayan") == ("M", 1.0)    # absent from the rolls table
    assert name_gender("Meera") == ("F", 1.0)    # 51% female in the table (parsing noise)


@pytest.mark.parametrize("name", ["Tripathi", "Pillai", "Singh"])
def test_mixed_names_in_the_table_give_no_cue(name):     # unisex first names and surnames are mixed in the rolls
    assert name_gender(name) == (None, 0)


def test_letter_model_on_held_out_names():
    from gender.names import held_out_check
    r = held_out_check()
    assert r["covered"] > 0.35 and r["accuracy"] > 0.95 and r["ambiguous_flagged"] < 0.15


def test_ms_degree_is_not_an_address():
    assert score_call("Agent: Our doctors are MD, MS doctors.\nCustomer: Okay.")["caller_gender"] == "Unknown"


def test_discussing_with_husband_is_not_a_handover():  # AVT-011: "I will talk to my husband and tell you"
    assert score_call(call("AVT-011"))["mixed_call"] is False


@pytest.mark.parametrize("name,gender", [("Dev Mehta", "M"), ("Rahul Sharma", "M"), ("Amit Gupta", "M"), ("Priya Verma", "F")])
def test_full_name_is_judged_by_first_name(name, gender):   # AVT-041: "Dev Mehta ji" scored female from the surname ending
    assert name_gender(name)[0] == gender


@pytest.mark.parametrize("surname", ["Mehta", "Sharma", "Gupta", "Verma", "Mishra", "Joshi", "Tiwari"])
def test_common_surname_alone_gives_no_cue(surname):   # "Mehta ji" says nothing about gender
    assert name_gender(surname) == (None, 0)


def test_whole_call_swapped_labels_give_the_same_answer():
    sw = {"Agent": "Customer", "Customer": "Agent"}
    for tid, tr in _RECS.items():
        flipped = "\n".join(sw[l.split(":", 1)[0]] + ":" + l.split(":", 1)[1] if l.split(":", 1)[0] in sw else l
                            for l in tr.splitlines())
        assert score_call(flipped)["caller_gender"] == score_call(tr)["caller_gender"], tid
