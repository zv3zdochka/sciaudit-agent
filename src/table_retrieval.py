"""Find numeric evidence through both table rows and complete article blocks."""

import re
from collections import defaultdict

from src.baseline import format_block
from src.retrieval import rank_blocks, tokenize


def compact(block):
    text = block["text"]
    if block["kind"] == "table":
        text = "\n".join(re.sub(r" {2,}", "  ", line).strip() for line in text.splitlines())
    return {**block, "text": text}


def table_order(tables, query):
    units = []
    for table in tables:
        lines = [line.strip() for line in table["text"].splitlines() if line.strip()]
        header = " ".join(lines[: min(2, len(lines))])
        for line in lines[2:] or lines:
            if len(line.split()) >= 2:
                units.append({**table, "text": f"{header}\n{line}"})
    if not units:
        return tables
    row_scores = defaultdict(float)
    for row, score in rank_blocks(units, query):
        row_scores[row["bid"]] = max(row_scores[row["bid"]], score)

    def score(table):
        page = table.get("page", 1)
        page = page if isinstance(page, int) else 1
        return row_scores[table["bid"]] / (1 + 0.045 * max(0, page - 6))

    return sorted(tables, key=score, reverse=True)


def select_context(blocks, query, budget, top_k, *, expanded=False):
    """Reserve places for tables so long numeric blocks can reach the verifier."""
    tables = [compact(block) for block in blocks if block["kind"] == "table"]
    prose = [block for block in blocks if block["kind"] != "table"]
    scores = rank_blocks(prose, query) if prose else []
    ranked_tables = table_order(tables, query)
    selected = {}
    remaining = budget

    def add(block):
        nonlocal remaining
        length = len(format_block(block)) + 2
        if block["bid"] not in selected and length <= remaining:
            selected[block["bid"]] = block
            remaining -= length

    # Keep several competitive tables, then fill the balance with relevant prose.
    for table in ranked_tables[: (7 if expanded else 4)]:
        if len(format_block(table)) <= budget * (0.50 if expanded else 0.40):
            add(table)
    for block, _ in scores[: top_k + (12 if expanded else 5)]:
        add(block)
    if not selected:
        raise ValueError("No complete blocks fit in the context")
    return [selected[block["bid"]] for block in blocks if block["bid"] in selected]


def number_tokens(text):
    return {token for token in tokenize(text) if re.fullmatch(r"\d+(?:\.\d+)?", token)}
