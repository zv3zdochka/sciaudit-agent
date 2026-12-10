"""One model call on the claim and article, with logged context coverage."""

from src.retrieval import rank_blocks
from src.validation import parse_object, validate_prediction

INSTRUCTIONS = """Проверь одно научное утверждение по материалам статьи ниже. Используй сведения из этих блоков. Самостоятельно найди фрагменты, по которым можно проверить утверждение.

Выбери один вердикт:
- warranted — данные подтверждают утверждение в указанных условиях.
- overclaimed — данные подтверждают более узкий или слабый вывод.
- contradicted — данные прямо противоречат утверждению.
- insufficient — данных недостаточно для подтверждения или опровержения.

Верни один JSON-объект без Markdown с полями:
- instance_id — ID утверждения как во входе.
- verdict — один из четырех вердиктов.
- confidence — число от 0 до 1.
- predicted_eids — список ID блоков с доказательствами. Используй только ID из статьи. Если подходящих блоков нет, верни [].
- issue_tags — список подходящих тегов из numerical_inconsistency, unsupported_generalization, evidence_missing_or_incomplete, comparison_not_supported, mismatched_experimental_conditions, other. Если тегов нет, верни [].
- rationale_short — короткое обоснование на русском."""


def format_block(block):
    return (
        f"[{block['bid']}] PDF p. {block.get('page', '?')} | "
        f"{block.get('section', '')} | {block['kind']}\n{block['text']}"
    )


def prompt_prefix(case, paper):
    return (
        f"{INSTRUCTIONS}\n\ninstance_id: {case['instance_id']}\n"
        f"Утверждение: {case['claim']['text']}\n\nСтатья: {paper['title']}\n\n\n"
    )


def format_context(blocks):
    return "\n\n".join(map(format_block, blocks)) + "\n"


def select_blocks(blocks, priority, budget, limit=None):
    """Select complete blocks by priority and restore the article order."""
    chosen = set()
    for block in priority:
        if limit is not None and len(chosen) >= limit:
            break
        size = len(format_block(block)) + 2
        if size <= budget:
            chosen.add(block["bid"])
            budget -= size
    if not chosen:
        raise ValueError("Context budget is too small for any selected article block")
    return [block for block in blocks if block["bid"] in chosen]


def run_baseline(case, paper, complete, log, *, max_context_chars):
    prefix = prompt_prefix(case, paper)
    blocks = paper["blocks"]
    prompt = prefix + format_context(blocks)
    policy = "full_article"
    selected = blocks
    if len(prompt) > max_context_chars:
        priority = [block for block, _ in rank_blocks(blocks, case["claim"]["text"])]
        selected = select_blocks(blocks, priority, max_context_chars - len(prefix))
        prompt = prefix + format_context(selected)
        policy = "bm25_claim"
    bids = [block["bid"] for block in selected]
    log("baseline_context", {
        "policy": policy, "selected_bids": bids, "article_blocks": len(blocks),
    })
    prediction = parse_object(complete("baseline", prompt).content)
    validate_prediction(prediction, case["instance_id"], set(bids))
    return prediction
