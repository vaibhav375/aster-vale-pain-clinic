import pytest

from labeler.preprocess import Turn, estimate_tokens, parse_turns, render


def test_parse_turns_joins_unlabelled_lines():
    assert parse_turns("Agent: Hello.\nCustomer: Hi\ncontinued\nDoctor: Yes") == [Turn(1, "agent", "Hello."), Turn(2, "customer", "Hi continued"), Turn(3, "other", "Yes")]
def test_render_collapses_repeated_filler():
    t = parse_turns("Agent: Hello.\nAgent: Hello.\nAgent: Hello. Hello.\nCustomer: Hello.")
    assert render(t) == "[1] A: Hello.\n[3] A: Hello. Hello.\n[4] C: Hello."
def test_render_trims_middle_of_long_transcript():   # Review Focus 1
    t = [Turn(i, "agent" if i % 2 else "customer", "word " * 30) for i in range(1, 401)]
    out = render(t, max_tokens=3300)
    assert estimate_tokens(out) <= 3300 and "turns omitted" in out
    assert out.startswith("[1] ") and all(f"[{i}] " in out for i in range(361, 401))
def test_empty_transcript():      assert parse_turns("") == [] and render([]) == ""
def test_estimate_tokens():       assert estimate_tokens("x" * 35) == 10


@pytest.mark.parametrize("n,size", [(60, 350), (30, 1000), (1, 40000)])   # review: few, long turns were never trimmed
def test_render_fits_budget_with_few_long_turns(n, size):
    t = [Turn(i, "agent" if i % 2 else "customer", "x" * size) for i in range(1, n + 1)]
    out = render(t, max_tokens=3300)
    assert estimate_tokens(out) <= 3300 and out.startswith("[1] ") and f"[{n}] " in out


SWAPPED = ("Customer: Hello, I'm calling from Aster Vale. Our doctor can see you; shall I book a consultation?\n"
           "Agent: I have pain in my knee and my back.\nCustomer: We treat this. I'll share the details on WhatsApp.\n"
           "Agent: Okay.")


def test_whole_call_swapped_labels_are_read_from_the_dialogue():
    t = parse_turns(SWAPPED)
    assert [x.speaker for x in t] == ["agent", "customer", "agent", "customer"]


def test_labels_kept_when_the_dialogue_is_not_clearly_swapped():
    assert [x.speaker for x in parse_turns("Customer: Hello.\nAgent: Hi, appointment?")] == ["customer", "agent"]
