"""Layout-aware local importer for the reviewed 17-page Alumnx overview."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

import pdfplumber


ROOT = Path(__file__).resolve().parent
LOCAL = ROOT / ".alumnx" / "overview_local.json"
# Number of rows in each ruled table of this edition, including headings.
LAYOUT = [
    [], [5], [4, 4], [1], [4, 1, 6], [7], [8, 1], [], [5], [], [5],
    [6, 3], [3, 3, 3], [3], [], [1, 4, 6], [2],
]
CONTEXT = {
    3: "What we do", 6: "AI FDE Accelerator", 7: "AI FDE Accelerator",
    8: "Personalised AI Mentorship", 10: "Practical roadmap for software engineers",
    11: "Interview preparation", 15: "Success stories", 17: "FDE Talent Hunt",
}
LABELS = {
    (4, 1): "Founder credentials", (5, 2): "Accelerator dates and sessions",
    (7, 2): "Personalised AI Mentorship fees and cohort",
    (16, 1): "FDE Talent Hunt dates and deadline",
}
CONTROLS = re.compile(r"https?://\S+|[\w.+-]+@[\w.-]+|(?:\+91\s*)?\d{5}\s*\d{5}|\S*linkedin\.com/\S+", re.I)


def clean(value):
    return " ".join(value.split())


def glyphs(text):
    return Counter("".join(text.split()))


def extract_page(page):
    """Read each body glyph once, keeping table cells in their own row."""
    number = page.page_number
    tables = page.find_tables()
    if [len(table.rows) for table in tables] != LAYOUT[number - 1]:
        raise ValueError(f"Unexpected table layout on page {number}. Review this edition locally.")
    blocks = []
    for line in page.extract_text_lines():
        y = line["top"]
        if number != 1 and not 50 <= y < 790:
            continue
        if any(table.bbox[1] <= y <= table.bbox[3] for table in tables):
            continue
        size = max(char["size"] for char in line["chars"])
        blocks.append((y, {"text": clean(line["text"]), "size": round(size, 1)}))
    for table_id, table in enumerate(tables, 1):
        for row, cells in zip(table.rows, table.extract(), strict=True):
            blocks.append((row.bbox[1], {"table": table_id, "cells": [clean(cell or "") for cell in cells]}))
    blocks = [item for _, item in sorted(blocks, key=lambda pair: pair[0])]
    original = "".join(char["text"] for char in page.chars if number == 1 or 50 <= char["top"] < 790)
    recovered = "".join(item.get("text", "") + "".join(item.get("cells", [])) for item in blocks)
    if not original or glyphs(original) != glyphs(recovered):
        raise ValueError(f"Body text coverage failed on page {number}.")
    return blocks


def table_rows(rows, label):
    if label:
        return [" | ".join(row) for row in rows]
    headers = rows[0]
    if headers[0] == "Website":
        return [f"{key}: {value}" for key, value in rows]
    if headers[0] == "Key ingredients":
        return [f"{key}: {value}" if value else key for key, value in rows]
    result = []
    for row in rows[1:]:
        result.append(" | ".join(
            f"{header}: {value}" if header else value
            for header, value in zip(headers, row, strict=True)
        ))
    return result


def page_sections(number, blocks):
    heading = CONTEXT.get(number, "Alumnx AI Labs")
    section = heading if number in (6, 7, 17) else ""
    pending = []
    seen_tables = set()
    for block in blocks:
        if "table" in block:
            index = block["table"]
            if index in seen_tables:
                continue
            seen_tables.add(index)
            if pending and pending != [heading.split(" ? ")[-1]]:
                yield heading, pending
            pending = []
            label = LABELS.get((number, index))
            rows = [item["cells"] for item in blocks if item.get("table") == index]
            yield label or heading, table_rows(rows, label)
            continue

        line = block["text"]
        if number != 1 and block["size"] >= 12.5 and not line.startswith("Eligibility:"):
            if pending:
                yield heading, pending
                pending = []
            if re.match(r"^\d+\.\d+\s", line) or block["size"] >= 20:
                section = line
                heading = line
            else:
                heading = f"{section} · {line}" if section else line
            pending.append(line)
        elif number == 1 or block["size"] == 12 or line.startswith(("•", "Eligibility:")):
            pending.append(line)
        elif not pending or pending[-1].endswith((".", "!", "?", "”")):
            pending.append(line)
        else:
            pending[-1] += " " + line
    if pending:
        yield heading, pending


def pack(units):
    """Keep rows intact and split very long ones at field or word boundaries."""
    group = ""
    for unit in units:
        if not unit:
            continue
        while len(unit.encode("utf-8")) > 400:
            if group:
                yield group
                group = ""
            prefix = unit.encode("utf-8")[:400].decode("utf-8", "ignore")
            split = prefix.rfind(" | ")
            if split < 80:
                split = prefix.rfind(" ")
            if split <= 0:
                raise ValueError("Unbroken text exceeds passage limit.")
            yield unit[:split].rstrip()
            context = unit.split(" | ")[0] if unit.startswith("Week:") else ""
            unit = unit[split:].lstrip(" |")
            if context and not unit.startswith(context):
                unit = f"{context} | {unit}"
        combined = f"{group}\n{unit}" if group else unit
        if len(combined.encode("utf-8")) > 400:
            yield group
            group = unit
        else:
            group = combined
    if group:
        yield group


def public_text(value, founder):
    text = CONTROLS.sub("[contact in original PDF]", value)
    text = text.replace(founder, "the founder and CEO").replace(founder.split()[0], "the founder")
    return text.replace("Phone / WhatsApp: [contact in original PDF]", "Phone / WhatsApp: see page 3 of the PDF")


def build_seed(pages):
    if len(pages) != len(LAYOUT):
        raise ValueError("Expected the reviewed 17-page edition.")
    name = next(row["text"] for row in pages[3] if row.get("text", "").startswith("2. About "))[9:].strip()
    company = pages[0][1]["text"]
    passages = []
    for number, blocks in enumerate(pages, 1):
        if number in (14, 15):
            # Named outcomes and verbatim personal statements stay in the local archive.
            blocks = [item for item in blocks if item.get("size") != 12]
            if number == 14:
                stop = next(i for i, item in enumerate(blocks) if item.get("text", "").startswith("5.6 "))
                blocks = blocks[:stop + 2]
            else:
                start = next(i for i, item in enumerate(blocks) if item.get("text", "").startswith("What the stories"))
                blocks = blocks[start:]
        sections = list(page_sections(number, blocks))
        if number in (14, 15):
            # Only non-identifying skill and learning themes from the personal quotes.
            themes = [
                "daily structure", "hands-on projects", "live sessions", "daily assessments",
                "building and shipping", "prompt engineering", "production APIs", "production app",
                "real backend", "frontend", "videos", "assessment", "GATE", "industry",
                "FastAPI", "SQL", "AI systems", "interviews", "AI", "GenAI", "LLMs",
            ]
            statements = []
            for block in pages[number - 1]:
                if block.get("size") == 12:
                    statements.append("")
                elif statements and block.get("text", "").startswith("What the stories"):
                    break
                elif statements:
                    statements[-1] += " " + block["text"]
            for i, statement in enumerate(statements, 1):
                tags = [term for term in themes if re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", statement, re.I)]
                if tags:
                    sections.append(("5.6 Success stories", [f"Anonymous story {i} on page {number} mentions: {', '.join(tags)}."]))
        for heading, units in sections:
            heading = public_text(heading, name)
            for chunk in pack(public_text(unit, name) for unit in units):
                if number == 3 and "Office:" in chunk:
                    heading = "Contact - Office address and contact channels"
                index = len(passages) + 1
                passages.append({
                    "chunk_id": f"p{number:02}-{index:03}", "heading": heading,
                    "page": number, "content": chunk,
                })
    return {"source": f"{company} Company and Program Overview", "version": "overview-full-1", "passages": passages}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, nargs="?")
    parser.add_argument("--find-local", help="Search the complete local extraction without any provider calls.")
    args = parser.parse_args()
    if args.find_local:
        pages = json.loads(LOCAL.read_text(encoding="utf-8"))["pages"]
        from source_search import search_rows

        for number, line in search_rows(pages, args.find_local):
            print(f"Page {number}: {line}")
        return
    if not args.pdf:
        parser.error("Provide the PDF path or --find-local.")
    with pdfplumber.open(args.pdf) as document:
        if len(document.pages) != 17:
            raise SystemExit("Expected 17 pages.")
        pages = [extract_page(page) for page in document.pages]
    seed = build_seed(pages)
    LOCAL.parent.mkdir(exist_ok=True)
    LOCAL.write_text(json.dumps({
        "sha256": hashlib.sha256(args.pdf.read_bytes()).hexdigest(), "pages": pages,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    draft = LOCAL.with_name("review_seed.json")
    draft.write_text(json.dumps(seed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Page | tables | rows incl. headers | passages")
    for number, layout in enumerate(LAYOUT, 1):
        count = sum(p["page"] == number for p in seed["passages"])
        print(number, len(layout), sum(layout), count)
        if not count:
            raise ValueError("Missing page.")
    print("Local extraction verified. Review .alumnx/review_seed.json before promoting it.")


if __name__ == "__main__":
    main()
