# Firebird Agent Harness — Benchmarks

> Воспроизводимый бенчмарк качества работы AI-агентов с **Firebird 5.0.4** (ODS 13.1, мини-ERP БД: 17 таблиц, **142 841 строка**, 65 проиндексированных статистик, 16 эталонных задач по 5 категориям).
> Подробнее об устройстве стенда, метриках и классификации ошибок: [docs/guide/evals-and-stand.md](docs/guide/evals-and-stand.md) и [docs/eval-notes.md](docs/eval-notes.md).

## Методология

Каждая модель прогоняется через [`evals/runner.py`](evals/runner.py) (`pydantic-evals`) в 4 режимах:
- **`baseline`** — только список таблиц и промпт (имитация обычного чата с LLM).
- **`skills`** — промпт + пакет [`skills/firebird-*`](skills/) в системном промпте (без MCP-тулов).
- **`minimal`** — 8 компактных инструментов `fb_*` + ультракороткий блок (~80 токенов, профиль для frontier-моделей).
- **`guided`** — 8 инструментов + `skills/firebird-*` + пошаговый протокол (профиль для open-weight / локальных моделей, в т.ч. `Qwen/Qwen3.8-27B-FP8`).

*(Режим **`reference`** — детерминированный oracle self-check всех 16 `reference_sql` против живого Firebird 5.0.4.)*

## Сводная таблица результатов

| Model | Mode | Tasks | PREPARE % | Exact Result % | Good Plan % | Lint Clean % | IO Eff | Avg Iters | Tokens | Avg Latency (s) | Status |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `reference-oracle` | `reference` | 16 | **100.0%** | **100.0%** | **100.0%** | **100.0%** | **1.00** | 1.00 | 0 | 0.00 | Verified on Firebird 5.0.4 |
| `Qwen/Qwen3.8-27B-FP8` (RedCode) | `baseline` | 16 | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | Planned |
| `Qwen/Qwen3.8-27B-FP8` (RedCode) | `skills` | 16 | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | Planned |
| `Qwen/Qwen3.8-27B-FP8` (RedCode) | `minimal` | 16 | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | Planned |
| `Qwen/Qwen3.8-27B-FP8` (RedCode) | `guided` | 16 | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | Planned |
| `Frontier LLM` | `minimal` vs `guided` | 16 | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | Planned |

## Как воспроизвести и обновить таблицу

```bash
# 1. Поднять Firebird 5 и наполнить мини-ERP БД (~30 сек)
docker-compose up -d firebird --wait
docker-compose --profile dev run --rm dev uv run fb-harness seed

# 2. Убедиться, что oracle-прогон всех 16 задач даёт 100%
docker-compose --profile dev run --rm dev uv run fb-harness eval --mode reference --no-save

# 3. Запустить прогон модели через любой OpenAI-compatible API
docker-compose --profile dev run --rm dev uv run fb-harness eval \
  --mode guided \
  --model "Qwen/Qwen3.8-27B-FP8" \
  --base-url "https://your-endpoint/v1" \
  --api-key "$EVAL_LLM_API_KEY"

# 4. Собрать свежий Markdown-отчёт по всем JSON-прогонам из evals/results/
docker-compose --profile dev run --rm dev uv run fb-harness report
```
