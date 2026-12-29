# `firebird-agent-harness` Documentation (`docs/`)

Central knowledge base, specification, architecture guides, and development log (`main` branch).

## Navigation

### Specification & References
- [`TZ.md`](./TZ.md) — full technical specification for `firebird-agent-harness` (Firebird Conf 2027).
- [`firebird-5-official-reference.md`](./firebird-5-official-reference.md) — verified summary of Firebird 5.0 Language Reference, Release Notes, and Red Database 5 compatibility notes.
- [`eval-notes.md`](./eval-notes.md) — benchmark environment and target model notes (including open-weight `Qwen/Qwen3.8-27B-FP8`).

### User & Developer Guides (`guide/`)
- [`guide/local-dev-stand.md`](./guide/local-dev-stand.md) — local Firebird 5.0 Docker stand, mini-ERP database seeding, and running the test suite.
- [`guide/architecture.md`](./guide/architecture.md) — AAA design principles, Token Budget, module layout, and the 8+1 MCP/CLI toolset.
- [`guide/security-and-modes.md`](./guide/security-and-modes.md) — `restricted`/`dev`/`write` access modes, `READ ONLY` TPB, `sqlparse` guardrails, two-phase `dry_run` -> `confirm_token` writes, PII masking, and `audit.jsonl`.
- [`guide/installation-and-agents.md`](./guide/installation-and-agents.md) — installation (`uv` / Docker `dev`), `minimal` vs `guided` profiles, and non-destructive `init`/`uninstall` guarantees.
- [`guide/skills-and-linter.md`](./guide/skills-and-linter.md) — `skills/firebird-*` pack (5 modules, 438 lines total) and static lint rules `FB001`–`FB010`.
- [`guide/evals-and-stand.md`](./guide/evals-and-stand.md) — mini-ERP schema (17 tables, 142,841 rows), 16 benchmark tasks, `pydantic-evals` runner, and reporting (see also [`../BENCHMARKS.md`](../BENCHMARKS.md)).

### Development Log & Tickets
- [`tickets.md`](./tickets.md) — complete ticket tracker across Stages 1–6 with statuses and artifact links.
- [`sessions/`](./sessions/) — per-session engineering notes (`YYYY-MM-DD-session-NN-<slug>.md`).
