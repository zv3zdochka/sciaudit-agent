"""Convert the six versioned source PDFs into page-addressable paper blocks."""

import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.request import urlopen

import pdfplumber
from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "data/submission/paper_sources.jsonl"
SCHEMA = ROOT / "schemas/paper.schema.json"

# PDF point coordinates measured from the top of each page. These bands contain
# titles, full-width figures or captions above/between columns.
WIDE_BANDS = {
    "p05_cub": {1: [(45, 215)], 6: [(60, 527)], 18: [(60, 535)],
                20: [(65, 505)], 21: [(65, 695)], 22: [(65, 546)],
                23: [(65, 482)], 24: [(65, 401)], 27: [(65, 329)], 30: [(65, 700)]},
    "p16_car_bench": {1: [(45, 218)], 2: [(65, 330)], 5: [(65, 337)]},
    "p27_tta": {1: [(66, 176)], 3: [(63, 280)], 6: [(63, 321)],
                13: [(67, 540)], 14: [(67, 313)]},
    "p35_math_perturb": {1: [(65, 207)], 2: [(63, 350)], 3: [(63, 246)],
                        4: [(62, 344)], 6: [(63, 318)], 7: [(63, 344)], 8: [(62, 241)]},
    "p50_flaw": {1: [(45, 172)], 2: [(67, 251)], 4: [(67, 371)]},
}

# (table number, column, first y, last y), including the caption. The positions
# keep numbers, symbols, row labels, units and multi-line headers together.
TABLES = {
    "p05_cub": {
        3: [(1, "R", 69, 195)], 4: [(2, "R", 69, 208)],
        8: [(3, "L", 69, 335), (4, "R", 69, 674)], 9: [(5, "L", 69, 521)],
        16: [(6, "W", 84, 766)], 17: [(7, "W", 90, 780)],
        19: [(8, "L", 69, 460)],
        20: [(9, "W", 69, 205), (10, "W", 208, 343), (11, "W", 346, 505)],
        21: [(12, "W", 69, 229), (13, "W", 232, 391), (14, "W", 394, 695)],
        22: [(15, "W", 69, 251), (16, "W", 256, 546)],
        23: [(17, "W", 69, 325), (18, "L", 491, 643), (19, "R", 491, 648)],
        24: [(20, "W", 70, 401)],
        27: [(21, "W", 69, 329), (22, "L", 335, 475), (23, "L", 478, 606)],
        29: [(24, "L", 69, 443)], 30: [(25, "W", 69, 700)],
        31: [(26, "L", 69, 233), (27, "L", 237, 465)],
    },
    "p16_car_bench": {
        2: [(1, "R", 348, 483)], 4: [(2, "R", 69, 205)],
        5: [(3, "R", 511, 642)], 7: [(4, "W", 69, 305)],
        9: [(5, "R", 69, 178)], 17: [(6, "W", 69, 274)],
    },
    "p27_tta": {
        4: [(1, "R", 64, 151)], 5: [(2, "W", 64, 387)],
        8: [(3, "W", 64, 205), (4, "R", 218, 476)],
        9: [(5, "W", 64, 186), (6, "R", 200, 392)],
        12: [(7, "W", 511, 719)], 14: [(8, "W", 313, 463)],
        15: [(9, "W", 64, 380)],
        16: [(10, "L", 123, 383), (11, "L", 499, 658)],
    },
    "p35_math_perturb": {
        5: [(1, "W", 72, 332)],
        13: [(2, "W", 224, 493), (3, "W", 562, 685)],
        14: [(4, "W", 72, 354)], 15: [(5, "W", 266, 524)],
        16: [(6, "W", 149, 447)], 17: [(7, "W", 73, 321)],
        18: [(8, "W", 154, 379)],
    },
    "p48_climb": {
        3: [(1, "W", 131, 228)], 6: [(2, "W", 68, 402)],
        14: [(3, "W", 323, 716)], 15: [(4, "W", 315, 552)],
        16: [(5, "W", 194, 537)], 19: [(6, "W", 94, 368), (7, "W", 421, 697)],
        20: [(8, "W", 112, 388), (9, "W", 479, 678)],
    },
    "p50_flaw": {
        3: [(1, "R", 480, 652)], 5: [(2, "L", 69, 245), (3, "R", 106, 319)],
        11: [(4, "L", 69, 268), (5, "L", 276, 383)],
    },
}

CAPTION = re.compile(r"^(?:Figure|Fig\.|Listing)\s*([0-9]+)\s*[:.]\s*")
HEADING = re.compile(
    r"^(?:(?:[1-9]\d*(?:\.\d+)*\.?|[A-K](?:\.\d+)+\.?)\s+[A-Z]"
    r"|[A-K]\.?\s+[A-Z][a-zA-Z]{2,}"
    r"|Abstract$|References$|Limitations$|Ethical Considerations$"
    r"|Acknowledg(?:e)?ments(?: and Disclosure of Funding)?$|Impact Statement$)"
)


def clean(text):
    return text.replace("\u00ad", "").replace("\u00a0", " ").strip()


def bold(line):
    chars = [c for c in line["chars"] if c["text"].isalnum()]
    return bool(chars) and sum(
        any(weight in c["fontname"].lower() for weight in ("bold", "cmbx", "cmb10", "romno9l-medi"))
        for c in chars
    ) / len(chars) > 0.8


def prose_blocks(crop):
    lines = crop.extract_text_lines(x_tolerance=1.4, y_tolerance=3)
    lines = [
        (line, clean(line["text"])) for line in lines
        if clean(line["text"])
    ]
    previous = None
    current = []
    kind = "text"
    label = None
    left = min((line["x0"] for line, _ in lines), default=0)
    for line, text in lines:
        is_bold = bold(line)
        heading = len(text) < 125 and HEADING.match(text) and (
            (is_bold and max(c["size"] for c in line["chars"]) >= 9.5) or bool(re.fullmatch(
                r"Abstract|References|Limitations|Acknowledg(?:e)?ments|Impact Statement", text
            ))
        )
        caption = CAPTION.match(text) if not (
            text.startswith("Figure ") and re.match(r"^Figure \d+\. (?:We draw|Data examples)", text)
        ) else None
        distance = line["top"] - previous["bottom"] if previous else 0
        indent = previous and line["x0"] > left + 8 and line["x0"] > previous["x0"] + 5
        new_paragraph = distance > 7 or (indent and current and current[-1].endswith((".", "!", "?")))
        if current and kind == "heading" and not heading and is_bold and distance < 7:
            current.append(text)
            previous = line
            continue
        if current and (heading or caption or new_paragraph or kind == "heading"):
            yield kind, label, join_paragraph(current)
            current = []
        if not current:
            kind = "heading" if heading else "caption" if caption else "text"
            label = f"{'Listing' if text.startswith('Listing') else 'Figure'} {caption[1]}" if caption else None
        current.append(text)
        previous = line
    if current:
        yield kind, label, join_paragraph(current)


def join_paragraph(lines):
    text = lines[0]
    for line in lines[1:]:
        if text.endswith("-") and line[0].isalnum():
            if line[0].islower() and not re.search(
                r"\b(?:fine|closed|open|self|in|test|time|multi|non|state|context)-$", text, re.I
            ):
                text = text[:-1]
            text += line
        else:
            text += " " + line
    return text


def span_sections(top, bottom, spans):
    """Partition the page into regions that should be read in one or two columns."""
    cursor = top
    for start, end in sorted(spans):
        if start > cursor:
            yield cursor, start, False
            cursor = start
        if end > cursor:
            yield cursor, end, True
            cursor = end
    if cursor < bottom:
        yield cursor, bottom, False


def table_text(crop, paper_id, number):
    annotation = ""
    if paper_id == "p48_climb" and number in {2, 5}:
        annotation = (
            "Dataset groups, top to bottom: IR ∈ [0, 5) (28 datasets), "
            "[5, 10) (24 datasets), [10, 50) (15 datasets), [50, 1000) (6 datasets)."
        )
    elif paper_id == "p16_car_bench" and number == 4:
        annotation = "Model groups, top to bottom: PROPRIETARY (first 9 rows), OPEN (last 3 rows)."
    if annotation:
        # The PDF prints these group labels vertically beside the numeric rows.
        crop = crop.filter(lambda obj: obj.get("upright", True))
    chars = crop.chars
    if paper_id == "p50_flaw" and number == 2:
        # The math font places the ± glyph 6 points below the digit baseline
        # according to its bounding box, although it is printed in the same row.
        chars = [
            {**char, **{key: char[key] - 6.05 for key in ("top", "bottom", "doctop")}}
            if char["text"] == "±" else char for char in chars
        ]
    raw = pdfplumber.utils.extract_text(
        chars, layout=True, layout_bbox=crop.bbox,
        layout_width=crop.width, layout_height=crop.height,
        x_tolerance=1.15, y_tolerance=1.6, x_density=2.1, y_density=3,
    )
    lines = [line.rstrip() for line in raw.splitlines() if line.strip()]
    if not lines:
        raise ValueError(f"{paper_id}, PDF page {crop.page_number}: empty Table {number}")
    offset = min(len(line) - len(line.lstrip()) for line in lines)
    text = "\n".join(line[offset:] for line in lines)
    return f"{annotation}\n{text}" if annotation else text


def page_blocks(page, paper_id):
    acl = paper_id in {"p05_cub", "p16_car_bench", "p50_flaw"}
    single_column = paper_id == "p48_climb" or (paper_id == "p35_math_perturb" and page.page_number >= 13)
    center = page.width / 2 if acl else 298
    left, right = (69, 529) if acl else (49, 562)
    top, bottom = (52, 787) if acl else (63, 727)
    if paper_id == "p48_climb":
        left, right, top, bottom = 100, 513, 66, 729
    if acl and page.page_number == 1:
        bottom = 775
    table_specs = TABLES.get(paper_id, {}).get(page.page_number, [])
    wide = [(a, b) for _, col, a, b in table_specs if col == "W"]
    wide.extend(WIDE_BANDS.get(paper_id, {}).get(page.page_number, []))
    # Merge intersecting full-width floats before dividing the page into columns.
    spans = []
    for start, end in sorted(wide):
        if spans and start <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(end, spans[-1][1]))
        else:
            spans.append((max(top, start), min(bottom, end)))

    def region(column, x0, x1, y0, y1):
        cursor = y0
        for n, col, start, end in sorted(table_specs, key=lambda item: item[2]):
            if col != column or start < y0 or end > y1:
                continue
            if start > cursor:
                yield from prose_blocks(page.crop((x0, cursor, x1, start)))
            yield "table", f"Table {n}", table_text(page.crop((x0, start, x1, end)), paper_id, n)
            cursor = end
        if cursor < y1:
            yield from prose_blocks(page.crop((x0, cursor, x1, y1)))

    if single_column:
        yield from region("W", left, right, top, bottom)
    else:
        for y0, y1, full_width in span_sections(top, bottom, spans):
            if full_width:
                yield from region("W", left, right, y0, y1)
            else:
                yield from region("L", left, center, y0, y1)
                yield from region("R", center, right, y0, y1)


def prepare(source, pdf_dir):
    paper_id = source["paper_id"]
    path = pdf_dir / f"{paper_id}.pdf"
    if not path.exists():
        with urlopen(source["pdf_url"], timeout=40) as response:
            contents = response.read()
        if hashlib.sha256(contents).hexdigest() != source["pdf_sha256"]:
            raise ValueError(f"{paper_id}: downloaded PDF differs from the recorded version")
        pdf_dir.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)
    if hashlib.sha256(path.read_bytes()).hexdigest() != source["pdf_sha256"]:
        raise ValueError(f"{path}: PDF differs from the recorded version")
    blocks = []
    section = "Front matter"
    with pdfplumber.open(path) as pdf:
        if len(pdf.pages) != source["pdf_pages"]:
            raise ValueError(f"{path}: unexpected page count")
        for page in pdf.pages:
            for kind, label, text in page_blocks(page, paper_id):
                if kind == "heading":
                    section = text
                block = dict(bid=f"b{len(blocks) + 1:04}", kind=kind,
                             text=text, section=section, page=page.page_number)
                if label:
                    block["label"] = label
                blocks.append(block)
    paper = dict(paper_id=paper_id, title=source["title"], blocks=blocks,
                 source={key: source[key] for key in ("doi", "authors", "year") if key in source})
    paper["source"]["url"] = source["source"]
    return paper


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-dir", type=Path, default=ROOT / ".cache/papers",
                        help="PDF cache, filled from the source URLs if needed")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data/papers")
    args = parser.parse_args()
    schema = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for line in SOURCES.read_text(encoding="utf-8").splitlines():
        source = json.loads(line)
        paper = prepare(source, args.pdf_dir)
        schema.validate(paper)
        (args.output_dir / f"{paper['paper_id']}.json").write_text(
            json.dumps(paper, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"{paper['paper_id']}: {len(paper['blocks'])} blocks")


if __name__ == "__main__":
    main()
