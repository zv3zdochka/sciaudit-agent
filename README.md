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

1. Найдите шесть записей для своей статьи в [inputs.jsonl](data/submission/inputs.jsonl) по полю `paper_id`. Используйте поля `instance_id`, `paper_id`, `article_path` и `claim` с текстом и типом утверждения.
2. Откройте PDF по `pdf_url` или JSON по `article_path`. Для сверки исходной формулировки найдите `instance_id` в [claim_sources.jsonl](reports/claim_sources.jsonl). `PDF p. N` означает страницу PDF с нумерацией от 1. Ссылки на фрагменты в разметке указываются через `bid` блоков статьи.
3. В [manual.jsonl](data/submission/manual.jsonl) находится ручная разметка команды. Поля `annotator_id` и `human_minutes` содержат ID участника и время проверки, указанное командой. Статус `draft` означает, что записи ожидают взаимной проверки.
4. Для будущего прогона LLM используйте `inputs.jsonl` и шесть JSON статей по `article_path`. Места формулировок и ручная разметка нужны команде для проверки.

Проверить готовые данные можно сразу после клонирования. Для повторного извлечения скрипт скачивает зафиксированные PDF в `.cache/papers/` и сверяет их SHA-256. Параметр `--pdf-dir` позволяет использовать уже скачанные PDF с именами `<paper_id>.pdf`.

```bash
python -m pip install -r requirements.txt
python scripts/validate.py --kind input --path data/submission/inputs.jsonl \
  --sources data/submission/paper_sources.jsonl \
  --claim-sources reports/claim_sources.jsonl --manual data/submission/manual.jsonl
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

Статьи, утверждения и ручная разметка подготовлены. В `data/submission/` сохранены исходные и проверенные ответы DeepSeek Low. Остальные ответы, промпты, время и токены доступны в [архиве эксперимента](data/experiments/llm_baselines/README.md). [Сравнение моделей](reports/baseline_experiments.md).

## Формат данных

- `schemas/paper.schema.json`: статья в JSON с упорядоченными `blocks` и уникальными внутри статьи `bid`.
- `schemas/claim_input.schema.json`: JSONL-вход `instance_id`, `paper_id`, `article_path`, `claim`. Во входе **нет** правильной метки или предварительно найденного evidence.
- `schemas/prediction.schema.json`: результат `verdict`, `confidence`, `predicted_eids`, `issue_tags`, `rationale_short`. **`predicted_eids` содержит `bid` блоков статьи** — это сохранённое для единообразия название поля, не отдельный набор `eid`.
- `schemas/student_annotation.schema.json`: разметка человека, исправления и согласованная версия (`supporting_eids` также содержит `bid`).
- `schemas/review.schema.json`: независимая проверка другим участником.

Формат `.jsonl`: один JSON-объект в одной строке, UTF-8. Все строки, относящиеся к одному утверждению, имеют один `instance_id`. `article_path` указывает на путь от корня проекта. Для реальных статей заполните `data/papers/`, а материалы для сдачи — `data/submission/`. Не копируйте синтетические примеры как реальные результаты.

В `data/examples/` лежат синтетические данные для демонстрации форматов. В `data/submission/` собраны входы, метаданные, ручная разметка, ответы моделей, взаимная проверка и согласованный эталон. Данные и журнал теста устойчивости находятся в [data/robustness](data/robustness/README.md).

## Запуск baseline и агента

Установите `requirements.txt` и задайте `ROUTERAI_API_KEY` в окружении. Оба режима используют DeepSeek V4 Flash через RouterAI, маршрут StreamLake и `--effort low` по умолчанию. Для готового корпуса baseline передаёт весь текст и повторяет архивный формат промптов. Если запрос превышает лимит, baseline выбирает целые блоки с помощью BM25 по исходному claim и логирует покрытие.

Агент v2 выделяет английские поисковые термины, ранжирует текстовые блоки и строки таблиц с их заголовками и передаёт отобранные блоки модели. После чернового вердикта Python проверяет формат, ссылки и наличие десятичных чисел из утверждения в процитированных блоках. При низкой уверенности, `insufficient` или проблеме проверки агент расширяет поиск и повторно сверяет вывод через API. Обычно требуются два API-вызова. В журнале сохраняются кандидаты, условия расширения и исходные ответы.

В [архиве v1](data/experiments/agent_versions/bm25_v1/README.md) сохранён первый полный прогон. Для его архитектуры используйте `--agent-version v1`: BM25 ранжирует целые блоки и передаёт до 12 кандидатов и на вердикт, и на отдельную перепроверку. `--top-k` управляет глубиной отбора, а `--max-context-chars` задаёт общий предел символов в запросе.

Проверка на одном синтетическом утверждении:

```bash
python run.py --method baseline --input data/examples/inputs.jsonl --output outputs/baseline_smoke.jsonl
python run.py --method agent --input data/examples/inputs.jsonl --output outputs/agent_smoke.jsonl --top-k 3
python scripts/validate.py --kind prediction --path outputs/agent_smoke.jsonl --inputs data/examples/inputs.jsonl
```

Для прогона на корпусе передайте `--input data/submission/inputs.jsonl` и новый путь в `outputs/`. Для отчёта сохраняйте отдельный лог каждого прогона. По умолчанию это `logs/<имя файла без .jsonl>.<метод>.jsonl`. Путь можно задать через `--log`. В логе агента остаются параметры, ранги и ID кандидатов, предварительный и итоговый ответы, причина изменений, а также время и usage отдельных API-вызовов. При повторе используйте новые пути для результата и лога: существующие результаты защищены от перезаписи.

Не коммитьте API-ключи, секреты и полные тексты статей без права на распространение.

## Результаты и проверка комплекта

[Статья PDF](reports/sciaudit_article.pdf) · [Аналитический отчёт](reports/report.md) · [Метрики и расходы](data/experiments/final_evaluation/metrics.csv) · [Логи v2](data/experiments/agent_versions/table_aware_v2/stages.jsonl) · [Прогон Codex](data/experiments/codex_cli/README.md).

Пересчёт по сохранённым ответам работает локально после установки зависимостей.

```bash
python scripts/score_experiments.py
python scripts/score_robustness.py
python scripts/check_submission.py --require-complete
```
