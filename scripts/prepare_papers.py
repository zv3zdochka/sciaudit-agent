"""Convert the six versioned source PDFs into page-addressable paper blocks."""

import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.request import urlopen

import pdfplumber
import pypdfium2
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


def table_lines(text):
    return [" ".join(line.split()) for line in text.splitlines()]


def format_cub_results(text):
    lines = table_lines(text)
    header = ["Model", "Method"]
    header.extend(f"{dataset} {context}" for dataset in ("CounterFact", "NQ", "DRUID")
                  for context in ("Gold", "Conflicting", "Irrelevant", "Total"))
    rows = ["\t".join(header)]
    group = []
    model_parts = []
    for index, line in enumerate(lines[2:], 2):
        if line.startswith(("Regular ", "Table ")):
            model = " ".join(model_parts)
            rows.extend("\t".join((model, method, *values)) for method, values in group)
            group = []
            model_parts = []
        if line.startswith("Table "):
            rows.append(" ".join(lines[index:]))
            break
        cells = line.split()
        prefix = " ".join(cells[:-12])
        match = re.fullmatch(
            r"(?:(.+?) )?(Regular|Fine-tuning|Prompting|Multi-agent|PH3 \+context|PH3 \+memory|COIECD|ACD)",
            prefix,
        )
        if not match or len(cells) < 13:
            raise ValueError(f"Invalid CUB results row: {line}")
        if match[1]:
            model_parts.append(match[1])
        group.append((match[2], cells[-12:]))
    return "\n".join(rows)


def format_car_scores(text):
    lines = table_lines(text)
    headers = ["Group", "Model", "SCORE Pass^3"]
    headers.extend(f"{task} {metric}" for task in ("Base", "Hallucination", "Disambiguation")
                   for metric in ("Pass@1", "Pass@3", "Pass^3"))
    rows = ["\t".join(headers)]
    model_parts = []
    for line in lines[3:]:
        cells = line.split()
        if cells[0] == "1":
            break
        if not re.fullmatch(r"\.\d{2}", cells[-1]):
            model_parts.append(line)
            continue
        model_parts.append(" ".join(cells[:-10]))
        model = " ".join(part for part in model_parts if part)
        model = re.sub(r"(?<!\S)1(?= |$)|(?<=32b)1$", "[1]", model)
        group = "PROPRIETARY" if len(rows) <= 9 else "OPEN"
        rows.append("\t".join((group, model, *cells[-10:])))
        model_parts = []
    if len(rows) != 13:
        raise ValueError("CAR-bench Table 4 should have 12 data rows")
    rows.extend(("", "[1] Models assessed after the initial benchmarking phase and therefore "
                 "omitted from subsequent figures and manual analysis.",
                 "Table 4: Performance scores across models and task types. Overall SCORE is "
                 "calculated as the average of Pass^3 scores across the three task types, not weighted by tasks."))
    return "\n".join(rows)


def format_climb_summary(text):
    lines = table_lines(text)
    headers = next(i for i, line in enumerate(lines) if line.startswith("Group Stat RUS "))
    methods = lines[headers].split()[2:]
    rows = lines[:headers - 2] + [
        lines[headers - 2],
        "\t".join(("Dataset IR group", "Statistic", "Metric", "Base", *methods)),
    ]
    groups = ("[0, 5)", "[5, 10)", "[10, 50)", "[50, 1000)")
    for i, line in enumerate(lines[headers + 1:headers + 25]):
        cells = line.split()
        metric_index = next(j for j, cell in enumerate(cells) if cell in ("AP", "F1", "BAC"))
        values = cells[metric_index + 1:]
        if len(values) != len(methods) + 1:
            raise ValueError(f"Unexpected number of CLIMB columns: {line}")
        statistic = "Score (↑)" if i % 6 < 3 else "Rank (↓)"
        rows.append("\t".join((groups[i // 6], statistic, cells[metric_index], *values)))
    rows.extend(lines[headers + 25:])
    return "\n".join(rows)


def format_tta_corruptions(text, columns):
    lines = table_lines(text)
    first = next(i for i, line in enumerate(lines) if line.startswith("Source ✓ "))
    header = ["Method", "Realistic", *columns, "Average error rate (%)", "Δ (as reported)"]
    rows = lines[:first - 3] + ["\t".join(header)]
    paired = iter(lines[first + 4:])
    for line in lines[first:first + 4]:
        rows.append("\t".join(line.split()))
    for offline in paired:
        method, change = next(paired).rsplit(maxsplit=1)
        online = next(paired)
        rows.append("\t".join((method, *offline.split(), change)))
        rows.append("\t".join((method, *online.split(), "")))
    return "\n".join(rows)


def restore_layout(paper_id, blocks, path):
    """Repair audited PDF layout failures while retaining the existing block IDs."""
    by_id = {block["bid"]: block for block in blocks}
    removed = set()

    def get(bid):
        return by_id[bid]["text"]

    def put(bid, text, **fields):
        by_id[bid].update(text=text, **fields)

    def read_regions(page_number, regions):
        with pypdfium2.PdfDocument(path) as document:
            page = document[page_number - 1]
            height = page.get_height()
            text = page.get_textpage()
            for bid, (left, top, right, bottom) in regions.items():
                extracted = text.get_text_bounded(left, height - bottom, right, height - top)
                # PDFium marks discretionary hyphens with a control character.
                cleaned = re.sub(r"\x02\s*\n\s*", "", extracted).replace("\x02", "").strip()
                yield bid, " ".join(cleaned.split())

    if paper_id == "p05_cub":
        regions = {
            "b0087": (68, 72, 292, 136), "b0088": (68, 139, 292, 459),
            "b0089": (68, 461, 292, 657), "b0091": (68, 680, 292, 779),
            "b0093": (303, 72, 528, 260), "b0095": (303, 397, 528, 594),
        }
        for bid, text in read_regions(7, regions):
            put(bid, text.removeprefix("p "))
        for bid, text in read_regions(8, {"b0105": (68, 694, 292, 779)}):
            put(bid, text)
        for bid in ("b0233", "b0236"):
            put(bid, format_cub_results(get(bid)), section="A.1 CUB results")
        for bid in ("b0349", "b0355"):
            by_id[bid]["section"] = "C.1 CounterFact"
    elif paper_id == "p16_car_bench":
        put("b0087", format_car_scores(get("b0087")), section="4.2 Results")
        lines = table_lines(get("b0127"))
        rows = ["Model\tBase Pass^3 ↑\tLatency / LLM call ↓\tCost / task ↓"]
        first = next(i for i, line in enumerate(lines) if line.startswith("gpt-5 "))
        for line in lines[first:first + 3]:
            model, score, latency, cost = line.rsplit(maxsplit=3)
            rows.append("\t".join((model, score, latency, cost)))
        rows.append(" ".join(lines[first + 3:]))
        put("b0127", "\n".join(rows))
        put("b0117", get("b0117").replace("Pass ^ 5", "Pass^5")
            .replace("5 100 tasks", "5 × 100 tasks").replace("%), ×", "%),")
            .replace("5 90t.", "5 × 90t.").replace("5 50t.", "5 × 50t.")
            .replace("7 × (2.8%)", "7 (2.8%)").replace("sole-source ×", "sole-source"))
        put("b0073", "Each task t yields a binary success indicator r_t ∈ {0, 1}, where r_t = 1 "
            "only if all relevant metrics (Section 3.3) equal 1. Each task is evaluated k times, "
            "producing outcomes {r_t(1), …, r_t(k)}, which are aggregated to task-level scores and averaged across T tasks.")
        put("b0075", "Pass^k_t = 1[Σ_(i=1)^k r_t(i) = k].\n"
            "Pass@k (potential): Task scores 1 if solved in at least one trial.")
        put("b0076", "Pass@k_t = 1[Σ_(i=1)^k r_t(i) ≥ 1].\nBoth metrics are averaged across tasks:")
        put("b0077", "Pass^k = (1/T) Σ_(t=1)^T Pass^k_t; Pass@k = (1/T) Σ_(t=1)^T Pass@k_t.",
            kind="other")
    elif paper_id == "p27_tta":
        put("b0073", format_tta_corruptions(get("b0073"), (
            "Noise / gauss.", "Noise / shot", "Noise / impul.", "Blur / defoc.",
            "Blur / glass", "Blur / motion", "Blur / zoom", "Weather / snow",
            "Weather / frost", "Weather / fog", "Weather / brigh.", "Digital / contr.",
            "Digital / elast.", "Digital / pixel.", "Digital / jpeg",
        )), section="4.1. Episodic Evaluation of TTA")
        put("b0259", format_tta_corruptions(get("b0259"), (
            "Depth of field / Near focus", "Depth of field / Far focus", "Noise / Color quant.",
            "Noise / ISO noise", "Lighting / Low light", "Lighting / Flash", "Weather / Fog 3D",
            "Video / Bit error", "Video / H.265 ABR", "Video / H.265 CRF",
            "Camera motion / XY-mot. blur", "Camera motion / Z-mot. blur",
        )))
        # The caption spans both columns below the original extraction band.
        put("b0083", get("b0083") + " well in both realistic and current continual setups due to "
            "sample rejection. We report the standard deviation across 3 seeds.")
        put("b0088", (get("b0088") + " " + get("b0090"))
            .replace("C(g ) = 12 and TTAC-NQ C(g ) = 3", "C(g_TTAC-NQ) = 12 and C(g_TENT) = 3")
            .replace("one-TENT third", "one-third"))
        put("b0092", get("b0092").replace("C(g ) = 54 and MEMO C(g ) = 810", "C(g_MEMO) = 54 and C(g_DDA) = 810")
            .replace("adapting DDA for", "adapting for").replace("f (i.e. around 82%). This result θ", "f_θ (i.e. around 82%). This result"))
        by_id["b0112"]["section"] = "4.4. Results on Other Benchmarks and Architectures"
        by_id["b0130"]["section"] = "4.6. Effect of Hyper-parameter Tuning"
        put("b0119", get("b0117").removesuffix("-") + get("b0119"))
        removed.update(("b0084", "b0089", "b0090", "b0117"))
    elif paper_id == "p35_math_perturb":
        by_id["b0131"]["section"] = "3.1. Benchmarking the Performance of LLMs"
        for bid, text in read_regions(6, {
            "b0143": (54, 65, 261, 270),
            "b0144": (277, 65, 543, 270),
        }):
            put(bid, text.replace("10 3 \x01 = 120", "binom(10, 3) = 120")
                .replace("10 120 = 1 12 .", "10/120 = 1/12.").replace("1 12 .", "1/12."),
                kind="other", label="Figure 5 example")
        for _, text in read_regions(6, {"b0151": (305, 319, 470, 478)}):
            put("b0150", get("b0150") + " " + text)
        put("b0151", "o1-mini: mem., others. Claude-3.5-Sonnet: mem., others.",
            kind="other", label="Failure mode pie charts")
        for bid, text in read_regions(7, {
            "b0157": (54, 65, 316, 292),
            "b0158": (323, 65, 544, 292),
        }):
            put(bid, text.replace("\x04", "⌊").replace("\x05", "⌋")
                .replace("n 2 /4 ⌋", "n²/4⌋").replace("n 2 /9 ⌋", "n²/9⌋")
                .replace("⌊ (2m) 2 /4 ⌋", "⌊(2m)²/4⌋")
                .replace("⌊ (2m + 1)2/4 ⌋", "⌊(2m + 1)²/4⌋")
                .replace("⌋ 2", "⌋²").replace("m2 − m2", "m² − m²")
                .replace("2 ≤ 2k 3 + 1 9 < 3", "2 ≤ 2k/3 + 1/9 < 3"),
                kind="other", label="Figure 6 example")
        removed.update(("b0142", "b0145", "b0156", "b0159", "b0160", "b0161", "b0163"))
        put("b0169", get("b0169").replace("n , the numwrong correct ber", "n_(wrong→correct), the number")
            .replace("fai → ls", "fails").replace("n , the numcorrect wrong → ber", "n_(correct→wrong), the number"))
        put("b0316", get("b0316").split("formula for each", 1)[0] + "formula for each 1 ≤ k ≤ N:")
        put("b0317", "pass@k = E_problem[1 − binom(N − c, k) / binom(N, k)], where c is the "
            "number of correct answers of the n runs.", kind="other")
    elif paper_id == "p48_climb":
        for bid, heading in (("b0014", "3.1 73 Reference Imbalanced Tabular Datasets"),
                             ("b0023", "3.2 29 Class-imbalanced Learning Algorithms")):
            block = by_id[bid]
            index = blocks.index(block)
            new_bid = f"b{len(by_id) + 1:04}"
            block["text"] = block["text"].removeprefix(heading).strip()
            new = dict(bid=new_bid, kind="heading", text=heading, section=heading, page=block["page"])
            blocks.insert(index, new)
            by_id[new_bid] = new
            for following in blocks[index + 1:]:
                if following["kind"] == "heading":
                    break
                following["section"] = heading
        for bid in ("b0032", "b0156"):
            put(bid, format_climb_summary(get(bid)))
        # Table 9 prints the same model columns as Table 8 at a smaller font size.
        accuracy = get("b0188").splitlines()
        runtime = get("b0189").splitlines()
        put("b0189", "\n".join((runtime[0], *accuracy[1:4], *runtime[2:])))
    elif paper_id == "p50_flaw":
        by_id["b0043"]["section"] = "3.2 Heuristic Evaluation Exaggerates Prompt Sensitivity of LLMs"
        left, right = get("b0077").split(" and high ranking consistency.", 1)
        put("b0078", (left.removesuffix("-") + get("b0078")).replace("LLM-asa-Judge", "LLM-as-a-Judge"))
        put("b0080", get("b0080") + " and high ranking consistency." +
            right.removesuffix("-") + get("b0082"))
        put("b0033", get("b0033").split(" Let P =", 1)[0] + " Let P = {p₁, p₂, …, pₙ} denote "
            "the set of prompt templates for a given benchmark D, and let f be the model under evaluation. "
            "The performance of model f under prompt p_i is denoted by A^(p_i)_(f,D). The prompt sensitivity "
            "of model f on dataset D is quantified as std_f = StdDev({A^(p_i)_(f,D)} for i = 1, …, n). "
            "A lower standard deviation indicates that the model’s performance is stable across different prompt templates.")
        put("b0034", get("b0034").split(" Given two templates", 1)[0] +
            " Given two templates p_i and p_j and the corresponding performance vectors "
            "{A^(p_i)_(f_k,D)}_(k=1)^K and {A^(p_j)_(f_k,D)}_(k=1)^K, we calculate Spearman’s rank correlation coefficient "
            "ρ_ij = 1 − 6 Σ_(k=1)^K d_k² / [K(K² − 1)], where d_k is the difference in rankings of the "
            "k-th model under prompts p_i and p_j, and K is the number of models. The rank correlation coefficient, "
            "ρ, ranges from −1 to 1, with higher values indicating stronger agreement in ranking consistency.")
        removed.update(("b0077", "b0082"))

    return [block for block in blocks if block["bid"] not in removed]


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
    paper = dict(paper_id=paper_id, title=source["title"], blocks=restore_layout(paper_id, blocks, path),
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
