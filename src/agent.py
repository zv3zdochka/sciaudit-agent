"""Analyze a claim, retrieve article blocks, then verify and self-check separately."""

import json

from src.baseline import format_context, prompt_prefix, select_blocks
from src.retrieval import rank_blocks
from src.validation import parse_object, validate_prediction


def review_result(content, draft, instance_id, bids):
    checked = parse_object(content)
    if "prediction" in checked or "check_reason" in checked:
        prediction = checked.get("prediction")
        reason = checked.get("check_reason")
        if not isinstance(prediction, dict) or not isinstance(reason, str) or not reason.strip():
            raise ValueError(f"{instance_id}: invalid self-check response")
        response_format = "wrapped"
    else:
        # Some responses use the standard prediction shape without a separate review note.
        prediction = checked
        reason = None
        response_format = "prediction_only"
    validate_prediction(prediction, instance_id, bids)
    return {
        "draft": draft,
        "prediction": prediction,
        "invalid_draft_bids": sorted(set(draft["predicted_eids"]) - bids),
        "changed_fields": [name for name in draft if draft[name] != prediction[name]],
        "check_reason": reason,
        "response_format": response_format,
    }


def run_agent(case, paper, complete, log, *, max_context_chars, top_k):
    iid = case["instance_id"]
    claim = case["claim"]["text"]
    blocks = paper["blocks"]
    analysis_prompt = (
        "Подготовь поисковый запрос для проверки научного утверждения по статье. "
        "Выдели методы, датасеты, метрики, числа, условия и направление сравнения. "
        "Дай английские поисковые термины, сохранив исходные имена и числа. "
        "Верни только JSON с ключами checks (непустой список коротких строк) "
        "и search_query (одна строка токенов для поиска). Вердикт не нужен.\n"
        f"Название статьи: {paper['title']}\nУтверждение: {claim}"
    )
    analysis = parse_object(complete("claim_analysis", analysis_prompt).content)
    checks = analysis.get("checks")
    search_query = analysis.get("search_query")
    if (not isinstance(checks, list) or not checks
            or any(not isinstance(check, str) or not check.strip() for check in checks)
            or not isinstance(search_query, str) or not search_query.strip()):
        raise ValueError(f"{iid}: invalid claim analysis")
    query = f"{claim}\n{search_query}"
    ranked = rank_blocks(blocks, query)
    prefix = prompt_prefix(case, paper)
    # Keep room for the independent review instructions and the preliminary answer.
    context_budget = max_context_chars - len(prefix) - 4_000
    selected = select_blocks(blocks, (block for block, _ in ranked), context_budget, top_k)
    bids = {block["bid"] for block in selected}
    log("retrieval", {
        "algorithm": "bm25",
        "query": query,
        "checks": checks,
        "article_blocks": len(blocks),
        "selected_bids": [block["bid"] for block in selected],
        "ranked_candidates": [
            {"bid": block["bid"], "score": round(score, 6)}
            for block, score in ranked if block["bid"] in bids
        ],
    })

    context = format_context(selected)
    draft_prompt = (
        prefix + context + "\nПункты проверки:\n" + json.dumps(checks, ensure_ascii=False)
    )
    draft = parse_object(complete("verdict", draft_prompt).content)
    validate_prediction(draft, iid)
    invalid_draft_bids = sorted(set(draft["predicted_eids"]) - bids)

    review_prompt = (
        "Выполни отдельную перепроверку предварительного ответа. "
        "Сначала сверь точные числа, метрику, методы, условия и силу утверждения с блоками статьи. "
        "Обрати внимание на прямые контрпримеры и противоречие между текстом и таблицами. "
        "Проверь, что каждая ссылка указывает на подходящий блок из переданного списка. "
        "Исправь вердикт, объяснение или ссылки, если нужно. "
        "Верни объект с ключами prediction (итоговый объект в формате ниже) "
        "и check_reason (кратко что проверено и почему ответ изменён или принят).\n\n"
        + prefix + context
        + "\nПредварительный ответ:\n" + json.dumps(draft, ensure_ascii=False)
        + "\nСсылки предварительного ответа вне доступных кандидатов:\n"
        + json.dumps(invalid_draft_bids, ensure_ascii=False)
        + "\nКороткий итоговый ответ помести в prediction."
    )
    checked = complete("self_check", review_prompt)
    result = review_result(checked.content, draft, iid, bids)
    log("self_check_result", result)
    return result["prediction"]
