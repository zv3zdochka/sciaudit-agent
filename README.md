# SciAudit Student — шаблон для разметки научных статей

В репозитории подготовлены шесть статей проекта и 36 утверждений из них. Статьи доступны как упорядоченные блоки текста, таблиц и подписей с номерами страниц исходного PDF.

## Статьи команды

| Участник | Статья | Машиночитаемый текст |
| --- | --- | --- |
| Олег | №50 Flaw or Artifact? ([EMNLP 2025](https://aclanthology.org/2025.emnlp-main.1006/)) | [p50_flaw.json](data/papers/p50_flaw.json) |
| Олег | №5 CUB ([ACL 2026](https://aclanthology.org/2026.acl-long.1151/)) | [p05_cub.json](data/papers/p05_cub.json) |
| Арина Яровенко | №35 MATH-Perturb ([ICML 2025](https://proceedings.mlr.press/v267/huang25k.html)) | [p35_math_perturb.json](data/papers/p35_math_perturb.json) |
| Арина Яровенко | №16 CAR-bench, контрольная статья ([ACL 2026](https://aclanthology.org/2026.acl-long.1886/)) | [p16_car_bench.json](data/papers/p16_car_bench.json) |
| Мирослава Ладудько | №27 Evaluation of Test-Time Adaptation ([ICML 2024](https://proceedings.mlr.press/v235/alfarra24a.html)) | [p27_tta.json](data/papers/p27_tta.json) |
| Мирослава Ладудько | №48 CLIMB ([arXiv v2](https://arxiv.org/abs/2505.17451v2)) | [p48_climb.json](data/papers/p48_climb.json) |

Версии, прямые ссылки на PDF и сведения о лицензиях находятся в [paper_sources.jsonl](data/submission/paper_sources.jsonl). JSON-файлы статей содержат текст соответствующих публикаций, преобразованный в блоки. Их атрибуция и условия использования указаны отдельно от лицензии кода.

## Как пользоваться данными

1. Найдите шесть записей для своей статьи в [inputs.jsonl](data/submission/inputs.jsonl) по полю `paper_id`. Поле `claim.source_location` указывает место исходной формулировки. `PDF p. N` означает страницу PDF с нумерацией от 1.
2. Откройте PDF по `pdf_url` или JSON по `article_path`. В JSON ищите по `section`, `page` и `label`. У каждого блока есть свой `bid`, который понадобится при ручной разметке.
3. Если добавляете утверждение, используйте уникальный `instance_id`, `paper_id`, `article_path` и объект `claim` с полями `text`, `claim_type` и `source_location`. По одной записи на строку. Формат показан в [синтетическом примере](data/examples/inputs.jsonl).

Проверить готовые данные можно сразу после клонирования. Для повторного извлечения скрипт скачивает зафиксированные PDF в `.cache/papers/` и сверяет их SHA-256. Параметр `--pdf-dir` позволяет использовать уже скачанные PDF с именами `<paper_id>.pdf`.

```bash
python -m pip install -r requirements.txt
python scripts/validate.py --kind input --path data/submission/inputs.jsonl --sources data/submission/paper_sources.jsonl
python scripts/prepare_papers.py
```

## Задача

Для каждого научного утверждения (`claim`) получить **полный текст статьи** и самостоятельно найти подтверждающие, ограничивающие или опровергающие фрагменты (`evidence`). Затем определить один из вердиктов `warranted`, `overclaimed`, `contradicted`, `insufficient`, обосновать его и сохранить ответ в JSONL.

Сравните независимую ручную разметку, **один вызов обычной LLM** и ваш **многошаговый агент**. Для ответов LLM и агента сохраняйте неизменённую и исправленную человеком версии. Итоговую разметку независимым образом проверяет другой студент. Отдельно исследуйте устойчивость агента при смыслосохраняющих изменениях входа.

## Что заполнять

- `src/paper_loader.py` — загрузка статьи, представленной полным набором текстовых и табличных блоков.
- `src/retrieval.py` — самостоятельный поиск релевантных блоков статьи, **без готового evidence на входе**.
- `src/baseline.py` — один вызов LLM с полной статьёй и `claim`.
- `src/agent.py` — отдельные этапы retrieval → verdict → self-check с сохранением промежуточных результатов.
- `src/validation.py` — контроль формата данных и существования ссылок на блоки `bid`.
- `run.py` — единый CLI-запуск baseline/agent.
- `scripts/check_submission.py`, `scripts/score.py` — проверка комплектности и расчет метрик.
- `requirements.txt` — зависимости ваших реализаций.
- `reports/report.md`, `reports/contributions.md` — исследовательский отчёт и личный вклад участников.
- `tests/` — собственные тесты команды.

Подготовка статей и проверка входных данных реализованы. Запуск baseline и агента относится к следующим этапам проекта.

## Формат данных

- `schemas/paper.schema.json`: статья в JSON с упорядоченными `blocks` и уникальными внутри статьи `bid`.
- `schemas/claim_input.schema.json`: JSONL-вход `instance_id`, `paper_id`, `article_path`, `claim`. Во входе **нет** правильной метки или предварительно найденного evidence.
- `schemas/prediction.schema.json`: результат `verdict`, `confidence`, `predicted_eids`, `issue_tags`, `rationale_short`. **`predicted_eids` содержит `bid` блоков статьи** — это сохранённое для единообразия название поля, не отдельный набор `eid`.
- `schemas/student_annotation.schema.json`: разметка человека, исправления и согласованная версия (`supporting_eids` также содержит `bid`).
- `schemas/review.schema.json`: независимая проверка другим участником.

Формат `.jsonl`: один JSON-объект в одной строке, UTF-8. Все строки, относящиеся к одному утверждению, имеют один `instance_id`. `article_path` указывает на путь от корня проекта. Для реальных статей заполните `data/papers/`, а материалы для сдачи — `data/submission/`. Не копируйте синтетические примеры как реальные результаты.

В `data/examples/` лежат синтетические (вымышленные) данные: статья, вход, ручная разметка, ответы моделей, их исправления, финальная разметка и иллюстрация проверки устойчивости. Готовые входы и метаданные лежат в `data/submission/`. Там же команда будет сохранять ручную разметку, результаты и проверки. Данные эксперимента на устойчивость будут в `data/robustness/`.

## Команды следующих этапов

```bash
python run.py --method baseline --input data/submission/inputs.jsonl --output data/submission/llm_raw.jsonl
python run.py --method agent --input data/submission/inputs.jsonl --output data/submission/agent_raw.jsonl
python scripts/check_submission.py --data-dir data/submission
python scripts/score.py --gold data/submission/final_annotations.jsonl --pred data/submission/agent_raw.jsonl
```

Эти команды задают интерфейс для дальнейшей реализации.

Не коммитьте API-ключи, секреты и полные тексты статей без права на распространение.
