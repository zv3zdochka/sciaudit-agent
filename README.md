# SciAudit

SciAudit проверяет научные утверждения по тексту статьи. Для каждого утверждения программа находит фрагменты с доказательствами, выносит вердикт и кратко его объясняет. Мы сравнили один запрос к LLM с агентом, который ищет фрагменты статьи и отдельно проверяет свой ответ. В корпусе шесть статей и 36 утверждений.

[Отчёт PDF](reports/sciaudit_article.pdf) · [Подробный отчёт](reports/report.md) · [Таблица результатов](data/experiments/final_evaluation/metrics.csv) · [Вклад участников](reports/contributions.md)

## Данные

| Статья | Участник | Текст статьи |
| --- | --- | --- |
| CUB | Олег Бациев | [JSON](data/papers/p05_cub.json) |
| Flaw or Artifact? | Олег Бациев | [JSON](data/papers/p50_flaw.json) |
| CAR-bench | Арина Яровенко | [JSON](data/papers/p16_car_bench.json) |
| MATH-Perturb | Арина Яровенко | [JSON](data/papers/p35_math_perturb.json) |
| Test-Time Adaptation | Мирослава Ладудько | [JSON](data/papers/p27_tta.json) |
| CLIMB | Мирослава Ладудько | [JSON](data/papers/p48_climb.json) |

В [inputs.jsonl](data/submission/inputs.jsonl) хранятся тексты утверждений и пути к статьям. Точное место каждого утверждения в оригинале указано в [claim_sources.jsonl](reports/claim_sources.jsonl), исходные PDF и сведения о лицензиях — в [paper_sources.jsonl](data/submission/paper_sources.jsonl). У абзацев, таблиц и подписей в JSON есть идентификаторы `bid`. По ним можно открыть фрагмент, на который ссылается ответ.

| Файл | Содержимое |
| --- | --- |
| [manual.jsonl](data/submission/manual.jsonl) | Исходная ручная разметка |
| [llm_raw.jsonl](data/submission/llm_raw.jsonl) и [llm_corrected.jsonl](data/submission/llm_corrected.jsonl) | Ответы DeepSeek Low до и после сверки |
| [agent_raw.jsonl](data/submission/agent_raw.jsonl) и [agent_corrected.jsonl](data/submission/agent_corrected.jsonl) | Ответы агента до и после сверки |
| [reviews.jsonl](data/submission/reviews.jsonl) и [final_annotations.jsonl](data/submission/final_annotations.jsonl) | Взаимная проверка и согласованная разметка для оценки |

## Запуск

Команды выполняются из корня репозитория. Для новых запросов нужен `ROUTERAI_API_KEY` в окружении. По умолчанию оба метода используют DeepSeek V4 Flash через StreamLake в режиме `low`.

```bash
python -m pip install -r requirements.txt
python run.py --method baseline --input data/submission/inputs.jsonl --output outputs/llm_raw.jsonl
python run.py --method agent --input data/submission/inputs.jsonl --output outputs/agent_raw.jsonl
```

Однопроходный метод передаёт модели утверждение и полную статью. При превышении лимита он отбирает блоки через BM25. Агент ранжирует абзацы и строки таблиц, запрашивает вердикт и проверяет формат ответа, ссылки и наличие десятичных чисел в процитированных блоках. Если проверка находит проблему, агент расширяет поиск и снова обращается к модели. Для сравнения с первым вариантом агента есть параметр `--agent-version v1`.

Ответы сохраняются в JSONL, журналы стадий — в `logs/`. Путь к журналу можно задать через `--log`. При повторном запуске используйте новое имя выходного файла.

## Результаты экспериментов

На этом наборе агент совпал с эталоном по 36 из 36 вердиктов против 32 из 36 у первого варианта. По ссылкам на доказательства результат другой: агент нашёл 40 из 57 эталонных блоков, а DeepSeek Low с полной статьёй — 43 из 57. В отдельном тесте на восьми утверждениях агент сохранил вердикт при обоих изменениях входа. Точный набор ссылок сохранился на 8 из 16 вариантов.

[Журнал агента](data/experiments/agent_versions/table_aware_v2/stages.jsonl) · [Архив ответов моделей](data/experiments/llm_baselines/README.md) · [Данные теста устойчивости](data/robustness/README.md)

Для проверки файлов, пересчёта результатов и запуска тестов API-ключ не нужен:

```bash
python scripts/check_submission.py --require-complete
python scripts/score_experiments.py
python scripts/score_robustness.py
python -m unittest discover -s tests
```

Схемы JSON находятся в [schemas/](schemas/), примеры входа и ответа — в [data/examples/](data/examples/). Корпус можно повторно извлечь из исходных PDF командой `python scripts/prepare_papers.py`.
