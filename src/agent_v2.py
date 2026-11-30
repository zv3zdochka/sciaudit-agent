"""Two-call verification with local evidence checks and conditional expansion."""

import json

from jsonschema import ValidationError

from src.baseline import format_context, prompt_prefix
from src.table_retrieval import number_tokens, select_context
from src.validation import parse_object, validate_prediction


def run_agent_v2(case, paper, complete, log, *, max_context_chars, top_k):
    iid = case["instance_id"]
    claim = case["claim"]["text"]
    blocks = paper["blocks"]
    analysis_prompt = (
        "Write one short English keyword query to find evidence in the paper below. "
        "Preserve datasets, model names, metrics, and exact experimental conditions. "
        "Include synonyms from scientific English and terms that would find counterexamples. "
        "Do not give a verdict or invent results. Return a single line of terms.\n"
        f"Paper: {paper['title']}\nClaim: {claim}"
    )
    try:
        terms = complete("claim_analysis", analysis_prompt).content.strip()
    except RuntimeError as error:
        if str(error) != "RouterAI returned an empty completion":
            raise
        # An empty expansion is a transport failure. Use the original claim as the search query.
        terms = ""
        log("claim_analysis_fallback", {"reason": "empty_completion", "strategy": "claim_text"})
    query = f"{claim}\n{terms}"
    prefix = prompt_prefix(case, paper)
    rules = (
        "Сверь режим и таблицу с формулировкой. При расхождении авторского абзаца "
        "и таблицы для того же режима явно приведи числа таблицы. Универсальное утверждение "
        "с реальным эффектом в заявленном направлении, но завышенной величиной или "
        "более узким охватом — overclaimed; противоположное направление в тех же условиях — "
        "contradicted. Оцени, есть ли данные для проверки, "
        "и ссылайся на таблицу для численного результата, если она доступна. "
        "Формулировки «обычно», «как правило» и «в среднем» допускают отдельные исключения; "
        "проверяй заявленный агрегат и конкретный режим. Общий тренд, явно описанный для "
        "этого режима, подтверждается, если численные данные не опровергают именно этот "
        "тренд. Сравнение одной пары и статистика другого режима его не опровергают. "
        "При счётном утверждении проверь все строки подходящей таблицы. "
        "Укажи краткое объяснение и только ключевые bid.\n\n"
    )
    context_budget = max_context_chars - len(prefix) - len(rules) - 3_000
    selected = select_context(blocks, query, min(19_000, context_budget), top_k)
    draft_bids = {block["bid"] for block in selected}
    log("retrieval", {
        "algorithm": "bm25_table_rows_and_prose",
        "query": query, "article_blocks": len(blocks),
        "selected_bids": [block["bid"] for block in selected],
    })
    draft = parse_object(complete("verdict", rules + prefix + format_context(selected)).content)
    issues = []
    try:
        validate_prediction(draft, iid, draft_bids)
    except (ValidationError, ValueError):
        issues.append("invalid_output")
    if draft.get("verdict") == "insufficient":
        issues.append("insufficient_evidence")
    if type(draft.get("confidence")) in (float, int) and draft["confidence"] < 0.85:
        issues.append("low_confidence")
    draft_refs = draft.get("predicted_eids")
    cited = {bid for bid in draft_refs if isinstance(bid, str)} if isinstance(draft_refs, list) else set()
    observed = number_tokens(" ".join(block["text"] for block in selected if block["bid"] in cited))
    claim_numbers = {number for number in number_tokens(claim) if "." in number}
    if claim_numbers - observed:
        issues.append("claim_decimal_missing_from_cited_blocks")
    log("self_check", {"issues": issues, "claim_decimals": sorted(claim_numbers),
                       "matched_decimals": sorted(claim_numbers & observed), "draft": draft})

    if not issues:
        log("self_check_result", {"prediction": draft, "changed_fields": [], "expanded": False})
        return draft

    expanded = select_context(blocks, query, min(32_000, context_budget), top_k, expanded=True)
    by_bid = {block["bid"]: block for block in [*selected, *expanded]}
    review_context = [by_bid[block["bid"]] for block in blocks if block["bid"] in by_bid]
    # Bound the union while retaining the expanded context if necessary.
    if len(format_context(review_context)) > context_budget:
        review_context = expanded
    log("expanded_retrieval", {"selected_bids": [block["bid"] for block in review_context]})
    review = (
        "Проверь утверждение заново по расширенному набору источников. "
        "Обрати внимание на проблему автоматической сверки и используй только переданные блоки. "
        f"Проблемы: {', '.join(issues)}.\n"
        f"Черновик: {json.dumps(draft, ensure_ascii=False)}\n\n"
        + rules + prefix + format_context(review_context)
    )
    final = parse_object(complete("expanded_self_check", review).content)
    validate_prediction(final, iid, {block["bid"] for block in review_context})
    log("self_check_result", {
        "prediction": final,
        "changed_fields": [field for field in final if draft.get(field) != final[field]],
        "expanded": True,
    })
    return final
