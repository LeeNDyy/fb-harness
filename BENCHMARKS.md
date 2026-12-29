# Firebird Agent Harness — Benchmarks

> Бенчмарк качества работы AI-агентов с **Firebird 5.0.4** (ODS 13.1, мини-ERP БД: 17 таблиц, **142 841 строка**, 16 эталонных задач по 5 категориям).
> Описание стенда, метрик и инструкция запуска прогонов: [docs/guide/evals-and-stand.md](docs/guide/evals-and-stand.md).

## Режимы сравнения

- **`baseline`** — без харнеса (только имена таблиц и промпт задачи).
- **`skills`** — промпт + пакет [`skills/firebird-*`](skills/) (без MCP-инструментов).
- **`minimal`** — 8 компактных MCP-тулов `fb_*` + короткий блок `AGENTS.md` (~80 токенов, для frontier-моделей).
- **`guided`** — 8 MCP-тулов + `skills/firebird-*` + пошаговый протокол (~250 токенов, для open-weight моделей).
- **`reference`** — детерминированный oracle self-check всех 16 эталонных `reference_sql` против живого Firebird 5.0.4.

## Сводная таблица результатов

| Model | Mode | Tasks | PREPARE % | Exact Result % | Good Plan % | Lint Clean % | IO Eff | Avg Iters | Tokens | Avg Latency (s) | Status |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `reference-oracle` | `reference` | 16 | **100.0%** | **100.0%** | **100.0%** | **100.0%** | **1.00** | 1.00 | 0 | 0.00 | Verified on Firebird 5.0.4 |
| `gpt-6.2-sol` (Sol / Codex) | `baseline` | 16 | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | Planned |
| `gpt-6.2-sol` (Sol / Codex) | `minimal` | 16 | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | Planned |
| `gpt-6.3-astra` (Astra) | `baseline` | 16 | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | Planned |
| `gpt-6.3-astra` (Astra) | `minimal` | 16 | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | Planned |
| `Qwen/Qwen3.8-27B-FP8` (RedCode) | `baseline` | 16 | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | Planned |
| `Qwen/Qwen3.8-27B-FP8` (RedCode) | `skills` | 16 | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | Planned |
| `Qwen/Qwen3.8-27B-FP8` (RedCode) | `guided` | 16 | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | Planned |
| `OpenCode Go` (DeepSeek / GLM / Kimi) | `baseline` vs `guided` | 16 | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | Planned |
