"""Build the one-page explainers TASK1_HOW_IT_WORKS.pdf and TASK2_HOW_IT_WORKS.pdf (needs reportlab; not a runtime dependency).

  python docs/make_pdfs.py
"""
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FONTS = "/System/Library/Fonts/Supplemental/"
try:  # embed Arial so every viewer shows the same page; fall back to the built-in Helvetica elsewhere
    for name, f in (("Body", "Arial"), ("Body-Bold", "Arial Bold"), ("Body-Italic", "Arial Italic"),
                    ("Body-BoldItalic", "Arial Bold Italic"), ("Mono", "Courier New")):
        pdfmetrics.registerFont(TTFont(name, f"{FONTS}{f}.ttf"))
    pdfmetrics.registerFontFamily("Body", normal="Body", bold="Body-Bold", italic="Body-Italic", boldItalic="Body-BoldItalic")
    BODY, BOLD, MONO = "Body", "Body-Bold", "Mono"
except Exception:
    BODY, BOLD, MONO = "Helvetica", "Helvetica-Bold", "Courier"

INK, MUTED, ACCENT, PALE, LINE = (colors.HexColor(c) for c in ("#1f2937", "#6b7280", "#1d4ed8", "#eef2ff", "#d1d5db"))
TITLE = ParagraphStyle("t", fontName=BOLD, fontSize=17, leading=21, textColor=INK)
SUB = ParagraphStyle("s", fontName=BODY, fontSize=9.5, leading=13, textColor=MUTED)
H = ParagraphStyle("h", fontName=BOLD, fontSize=11, leading=14, textColor=ACCENT, spaceBefore=7, spaceAfter=3)
P = ParagraphStyle("p", fontName=BODY, fontSize=9, leading=12.2, textColor=INK)
BOX = ParagraphStyle("b", parent=P, fontSize=8.2, leading=10.2, alignment=TA_CENTER)
CELL = ParagraphStyle("c", parent=P, fontSize=8.4, leading=10.6)


def flow(steps):
    """A row of boxes joined by arrows."""
    row, style = [], [("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
    for i, (head, body) in enumerate(steps):
        if i:
            row.append(Paragraph("<font size=13 color='#1d4ed8'>&#8594;</font>", BOX))
        row.append(Paragraph(f"<b>{head}</b><br/>{body}", BOX))
        c = len(row) - 1
        style += [("BACKGROUND", (c, 0), (c, 0), PALE), ("BOX", (c, 0), (c, 0), 0.6, ACCENT),
                  ("TOPPADDING", (c, 0), (c, 0), 5), ("BOTTOMPADDING", (c, 0), (c, 0), 5)]
    n = len(steps)
    w = (180 * mm - (n - 1) * 6 * mm) / n
    t = Table([row], colWidths=[w if i % 2 == 0 else 6 * mm for i in range(2 * n - 1)])
    t.setStyle(TableStyle(style))
    return t


def table(rows, widths, head=True):
    t = Table([[Paragraph(str(c), CELL) for c in r] for r in rows], colWidths=[w * mm for w in widths])
    st = [("GRID", (0, 0), (-1, -1), 0.4, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
          ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5)]
    if head:
        st += [("BACKGROUND", (0, 0), (-1, 0), PALE)]
    t.setStyle(TableStyle(st))
    return t


def numbered(items):
    return [Paragraph(f"<b>{i}. {h}</b> {b}", P) for i, (h, b) in enumerate(items, 1)]


def build(path, story):
    SimpleDocTemplate(path, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=13 * mm,
                      bottomMargin=11 * mm, title=story[0].text, author="").build(story)


def task1():
    s = [Paragraph("Task 1: how the call labeller works", TITLE),
         Paragraph("Aster Vale Pain Clinic. For every call transcript it outputs <b>disposition</b>, <b>sub_disposition</b>, "
                   "<b>lead_quality</b> and <b>next_call_at</b>, following the workbook's rules.", SUB), Spacer(1, 7),
         flow([("Transcript", "the call, turn by turn"), ("Read", "numbered turns, who is the agent"),
               ("Ask the LLM", "small factual questions, with quotes, 5 times"), ("Vote", "majority per answer"),
               ("Python rules", "workbook precedence, pairs, dates"), ("4 labels", "checked and logged")]),
         Paragraph("The big idea", H),
         Paragraph("A language model is good at <i>reading</i> a conversation; code is good at <i>following rules exactly</i>. "
                   "So the model never chooses a label or works out a date. It only answers small questions about what "
                   "happened in the call, each backed by the customer's or agent's exact words. Python then applies the "
                   "workbook's rules to those answers. Every rule can be read, tested and explained.", P),
         Paragraph("Step by step", H)]
    s += numbered([
        ("Read the call.", "The transcript is split into numbered turns. If the Agent and Customer labels are swapped for the "
         "whole call, the roles are worked out from what each side says. Very long calls keep their start and end."),
        ("Ask small questions.", "<font face='Mono'>openai/gpt-oss-120b</font> on Groq answers about 15 questions: Was there a "
         "real conversation about a pain need? Did the customer firmly refuse or ask not to be called? Was a consultation day "
         "<i>and</i> time agreed? Which reasons for not booking did the customer give, and are they still open at the end? "
         "Was a callback agreed, and which day and time words were said? Each answer carries a short quote."),
        ("Ask five times and vote.", "The same questions are asked 5 times and each answer is decided by majority, so one odd "
         "reading cannot change a label."),
        ("Second look at blockers.", "If two or more reasons are still open (about 7 of 50 calls), a short extra call sees only "
         "those reasons and the workbook's definitions, and names the customer's main one."),
        ("Apply the rules in Python.", "Outcome order (invalid, refusal, booked, follow-up, unable to assess), the allowed "
         "label pairs, the tie-break orders, the lead-quality order and the callback-time rules F1 to F12, counted from the "
         "call start in India time. Example: no agreed callback but \"call me later\" gives call start + 3 days at 11:00."),
        ("Check.", "Every record is validated. <font face='Mono'>verify_run.py</font> re-creates every label from the logged "
         "answers and checks that each quote really is in the transcript. 300 tests cover the code, including one per workbook rule clause."),
    ])
    s += [Paragraph("Results on the 50 labelled calls", H),
          table([["Disposition", "Sub-disposition", "Lead quality", "Next call at", "All four right", "Weighted score"],
                 ["98%", "80%", "94%", "90%", "74%", "<b>62.8 / 70</b>"]], [30, 30, 30, 30, 30, 30]),
          Spacer(1, 4),
          Paragraph("Cost about $0.46 per 50 calls on a paid Groq key (a free key works with one sample per call). Expect "
                    "about 53 to 63 on new calls: some of these 50 were looked at while improving the system, and runs differ "
                    "a little because the model is not fully deterministic. The weakest field is choosing between two "
                    "reasons that are both still open, where even the labelled examples are not always consistent.", P),
          Paragraph("What was tried", H),
          Paragraph("Asking the model for the labels directly (worse on every field; dates right only 27% of the time), high "
                    "reasoning effort (empty answers), a strict JSON schema (too costly) and 9 samples instead of 5 (no gain). "
                    "Each change was measured on the labelled calls before it was kept; the full history is in "
                    "<font face='Mono'>ITERATION_LOG.md</font>.", P)]
    build("TASK1_HOW_IT_WORKS.pdf", s)


def task2():
    s = [Paragraph("Task 2: how the caller-gender predictor works", TITLE),
         Paragraph("For every call transcript it outputs <b>Male</b>, <b>Female</b> or <b>Unknown</b> for the main caller, with "
                   "a confidence and the evidence it used. Plain Python rules: no transformer, no ML library, no API call.",
                   SUB), Spacer(1, 7),
         flow([("Transcript", "the call, turn by turn"), ("Find roles", "agent vs caller"),
               ("Collect cues", "address, kin words, name"), ("Score", "add capped weights"),
               ("Answer", "Male / Female / Unknown + evidence")]),
         Paragraph("The big idea", H),
         Paragraph("Use only what the conversation says <i>explicitly</i> about the caller: how the agent addresses them, how "
                   "they describe their own family, and their name. These cues are reliable and easy to check. When there "
                   "is no clear cue, the answer is <b>Unknown</b> instead of a guess.", P),
         Paragraph("The three cues", H),
         table([["Cue", "What it looks for", "Example", "Weight"],
                ["Agent address", "How the agent speaks to the caller (agent turns only)", "\"Yes, ma'am\", \"Hello sir\", \"Mr Sharma\"",
                 "up to 2.0"],
                ["Kin words", "How the caller describes their family", "\"my husband\" (female caller), \"I am her son\"", "3.0"],
                ["Name", "The caller's own name, looked up in a 23,844-name Indian electoral-roll table, then a hand list, "
                 "then a small letter-pattern model for unseen names", "\"I am Nandita\", \"Mahesh ji\"", "up to 2.5"]],
               [28, 72, 55, 25]),
         Paragraph("Step by step", H)]
    s += numbered([
        ("Find the roles.", "Turns are read as agent or caller. If the labels are swapped for the whole call, the roles are "
         "worked out from what each side says and swapped back."),
        ("Collect the cues.", "Address words count only in agent turns, and \"the madam will tell you\" (about someone else) is "
         "skipped. Common surnames and names used by both genders give no cue."),
        ("Score.", "Female cues add, male cues subtract, each type capped. Example: the agent says \"ma'am\" several times "
         "(+2.0) and the caller says \"my husband\" (+3.0): score +5.0, so Female with high confidence. A total near zero, or "
         "strong cues that disagree, gives Unknown."),
        ("Handle handovers.", "If the phone is passed on (\"let me give the phone to my husband\"), only the part where the "
         "main caller speaks most is scored, and the call is marked mixed."),
    ])
    s += [Paragraph("How well it works", H),
          table([["Check", "Result"],
                 ["Against a hand-checked reference for the 50 calls", "<b>50 of 50</b> (95% CI 93-100%)"],
                 ["Against a blind second annotator (an LLM, used only for evaluation)", "47 of 48 agree"],
                 ["With the agent's sir/ma'am removed", "half the calls become Unknown, none wrong"],
                 ["Speaker labels swapped for a whole call / 30% of turns mislabelled", "50 of 50 / 47 of 50"]], [120, 60]),
          Spacer(1, 4),
          Paragraph("<b>Why not learn it from speaking style?</b> A word-statistics classifier with the cue words removed scored "
                    "50%, a coin flip. Style alone does not show gender in these English translations, so the predictor "
                    "abstains rather than guess. <b>Limits:</b> text only (no voice); calls without sir/ma'am, a name or kin "
                    "words come back Unknown; the cues were built while looking at these 50 calls. Details are in "
                    "<font face='Mono'>GENDER_REPORT.md</font>.", P)]
    build("TASK2_HOW_IT_WORKS.pdf", s)


if __name__ == "__main__":
    task1()
    task2()
    print("TASK1_HOW_IT_WORKS.pdf, TASK2_HOW_IT_WORKS.pdf")
