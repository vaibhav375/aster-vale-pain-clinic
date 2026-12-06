"""Build data/labeled.jsonl and data/input_50.jsonl from the candidate workbook's "50 Labeled Calls" tab.

  .venv/bin/python make_data.py "FDE Hiring Assignment — Aster Vale Pain Clinic — Candidate.xlsx"

Standard library only (an .xlsx is a zip of XML). Multiline transcripts are kept as they are, the sheet's literal null
becomes JSON null, and input_50.jsonl keeps only the four input fields, so gold labels never reach the runner.
"""
import html
import re
import sys
import zipfile

from labeler.io import write_jsonl

INPUT_FIELDS = ("transcript_id", "call_started_at", "timezone", "transcript")
SHEET = "50 Labeled Calls"


def _text(si: str) -> str:
    return html.unescape("".join(re.findall(r"<t[^>]*>(.*?)</t>", si, re.S)))


def read_sheet(path: str, name: str) -> list[list[str]]:
    with zipfile.ZipFile(path) as z:
        strings = [_text(si) for si in re.findall(r"<si>(.*?)</si>", z.read("xl/sharedStrings.xml").decode(), re.S)]
        wb = z.read("xl/workbook.xml").decode()
        rels = z.read("xl/_rels/workbook.xml.rels").decode()
        rid = re.search(rf'<sheet [^>]*name="{re.escape(name)}"[^>]*r:id="(\w+)"', wb).group(1)
        target = re.search(rf'<Relationship [^>]*Id="{rid}"[^>]*Target="([^"]+)"', rels) or \
            re.search(rf'<Relationship [^>]*Target="([^"]+)"[^>]*Id="{rid}"', rels)
        xml = z.read("xl/" + target.group(1).lstrip("/").removeprefix("xl/")).decode()
    rows = []
    for row in re.findall(r"<row[^>]*>(.*?)</row>", xml, re.S):
        cells = {}
        for ref, attrs, body in re.findall(r'<c r="([A-Z]+)\d+"([^>]*?)(?:/>|>(.*?)</c>)', row, re.S):
            v = re.search(r"<v>(.*?)</v>", body or "", re.S)
            inline = re.search(r"<is>(.*?)</is>", body or "", re.S)
            cells[ref] = strings[int(v.group(1))] if v and 't="s"' in attrs else \
                _text(inline.group(1)) if inline else html.unescape(v.group(1)) if v else ""
        rows.append([cells.get(c, "") for c in sorted(cells, key=lambda c: (len(c), c))])
    return rows


def main(argv=None) -> int:
    path = (sys.argv[1:] if argv is None else argv)[0]
    header, *body = read_sheet(path, SHEET)
    recs = [{k: (None if v == "null" else v) for k, v in zip(header, r)} for r in body if any(r)]
    write_jsonl("data/labeled.jsonl", recs)
    write_jsonl("data/input_50.jsonl", [{k: r[k] for k in INPUT_FIELDS} for r in recs])
    print(f"data/labeled.jsonl, data/input_50.jsonl: {len(recs)} records; columns {header}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
