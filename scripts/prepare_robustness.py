"""Build the fixed eight-claim robustness set without reading annotations."""
import json
import re
from pathlib import Path
from textwrap import fill

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/robustness"
PARAPHRASES = {
    "p05_cub_01": "Для multi-agent на gold-контекстах DRUID авторы получили 0,42 по Спирмену между размером модели и её BCU.",
    "p05_cub_03": "На CounterFact с конфликтующими контекстами prompting, PH3 +context и fine-tuning каждый доводил BCU почти до единицы у каждой модели, ранее не достигавшей близкого к единице BCU. На NQ и DRUID сопоставимого роста не наблюдалось.",
    "p16_car_bench_04": "При трёх запусках GPT-5 с thinking на задачах disambiguation хотя бы раз удалось решить 68% задач, а во всех трёх запусках — 36%.",
    "p27_tta_01": "При реалистичной вместо обычной эпизодической оценке ImageNet-C средняя ошибка TTAC-NQ изменилась с 59,0% на 66,5% (+7,5 п. п.), а TENT — с 57,3% на 61,6% (+4,3 п. п.).",
    "p27_tta_02": "В реалистичной эпизодической оценке на ImageNet-C усреднённая по искажениям ошибка BN равнялась 66,7%, что на 1,7 п. п. меньше ошибки SAR при тех же настройках.",
    "p35_math_perturb_05": "На MATH-P-Simple добавление исходной задачи вместе с её решением как одного примера повысило точность относительно zero-shot у 17 из 18 моделей.",
    "p48_climb_02": "Для шести датасетов с наибольшим IR случайный undersampling и использующие его ансамбли обычно давали выше balanced accuracy, но ниже AUPRC и macro F1 по сравнению с base.",
    "p50_flaw_01": "При сравнении ранжирований одних и тех же четырёх открытых моделей между промптами на ARC-Challenge средняя корреляция Спирмена равнялась 0,3036 для эвристической оценки и 0,9187 для LLM-as-a-judge.",
}

def jsonl(path, rows):
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def format_article(article):
    blocks = []
    for block in article["blocks"]:
        original = block["text"]
        if block["kind"] == "table":
            # Preserve TSV delimiters and existing row boundaries.
            modified = "\n\n".join(line.rstrip() for line in original.splitlines())
        else:
            modified = "\n".join(fill(line, width=92, break_long_words=False,
                                        break_on_hyphens=False) for line in original.splitlines())
        assert re.sub(r"\s+", " ", original).strip() == re.sub(r"\s+", " ", modified).strip()
        blocks.append({**block, "text": modified})
    return {**article, "blocks": blocks}


def main():
    source = ROOT / "data/submission/inputs.jsonl"
    original = [row for row in map(json.loads, source.read_text(encoding="utf-8").splitlines())
                if row["instance_id"] in PARAPHRASES]
    assert len(original) == len(PARAPHRASES) == 8
    manifest, variants = [], []
    for row in original:
        iid = row["instance_id"]
        formatted = OUT / "papers" / f"{row['paper_id']}_format.json"
        paper = json.loads((ROOT / row["article_path"]).read_text(encoding="utf-8"))
        formatted.write_text(json.dumps(format_article(paper), ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
        for transform, fields in (
            ("claim_paraphrase", {"claim": {**row["claim"], "text": PARAPHRASES[iid]}}),
            ("article_format", {"article_path": formatted.relative_to(ROOT).as_posix()}),
        ):
            vid = f"{iid}_{transform}"
            variants.append({**row, **fields, "instance_id": vid})
            exact = transform == "article_format"
            manifest.append({"source_instance_id": iid, "variant_instance_id": vid,
                             "transformation": transform, "semantic_equivalence_checked": exact,
                             "checked_by": "automated_whitespace_check" if exact else None})
    jsonl(OUT / "original_inputs.jsonl", original)
    jsonl(OUT / "inputs.jsonl", variants)
    jsonl(OUT / "manifest.jsonl", manifest)


if __name__ == "__main__":
    main()
