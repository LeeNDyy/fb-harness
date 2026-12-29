# `firebird-agent-harness`

**An open-source agent harness (MCP + CLI + Agent Skills + static linter + eval suite) that makes Firebird 5.0 / Red Database 5 a first-class database for AI coding agents.**

LLMs are heavily biased toward PostgreSQL and MySQL — on Firebird they hallucinate column names, emit invalid syntax (`LIMIT`, `ILIKE`, `IFNULL`, `SET TERM` in DSQL), and ship `NATURAL` full-table scans. `fb-harness` gives any agent **8 compact, schema-aware tools** (live metadata, `PREPARE`/`EXPLAIN PLAN`, `MON$IO_STATS`), concise Firebird 5.0 skills, and safe `restricted` read-only defaults.

## Quick Start

Install from source (requires `uv` and a local `libfbclient` — or use the [Docker stand](docs/guide/local-dev-stand.md) with zero host dependencies):

```bash
git clone <repo-url>
cd firebird-agent-harness
uv tool install .
```

Connect `fb-harness` to your agent with a single non-destructive command (smart defaults pick `minimal` for frontier agents and `guided` for `all` / open-weight setups; existing user configs and skills are never overwritten):

```bash
fb-harness init claude            # project scope (minimal)
fb-harness init codex -g          # user/global scope (--scope user)
fb-harness init grok              # project scope (minimal)
fb-harness init all               # all agents (guided)
```

Handy short flags:
- `-n` (`--dry-run`) — preview every planned change without writing to disk;
- `-p minimal|guided` — switch profile anytime (`fb-harness init codex -p guided`);
- `fb-harness uninstall codex` — cleanly remove only `fb-harness`-managed entries.

Validate any SQL/PSQL file or query via static linter + live Firebird `PREPARE`:
```bash
fb-harness check query.sql --fail-on-natural
```

## Benchmark Highlights (Firebird 5.0.4, 16 Tasks)

- **Open-weight 27B + Harness (`93.8%` Exact, `100%` PREPARE)** beats unassisted frontier models (`50.0%`–`62.5%`) and matches frontier models with harness.
- **Zero schema hallucinations (`12 -> 0`)** and **zero dialect/PSQL errors (`10 -> 0`)** across 48 live runs.

See full tables, charts, and metric breakdowns in **[BENCHMARKS.md](BENCHMARKS.md)**.

## Documentation

- **[Local Docker Stand & Quick Verification](docs/guide/local-dev-stand.md)** — spin up Firebird 5.0, seed the 142k-row mini-ERP database, and run tests.
- **[Architecture & 8+1 Tools](docs/guide/architecture.md)** — AAA principles, Token Budget, module map, and `--json` CLI mirror.
- **[Security & Access Modes](docs/guide/security-and-modes.md)** — `restricted` / `dev` / `write`, two-phase `dry_run` writes, PII masking, and `audit.jsonl`.
- **[Installation & Agent Profiles](docs/guide/installation-and-agents.md)** — non-destructive `init`/`uninstall` for Claude, Codex, and Grok.
- **[Agent Skills & Static Linter](docs/guide/skills-and-linter.md)** — 5 Firebird 5.0 `SKILL.md` modules and lint rules `FB001`–`FB010`.
- **[Eval Stand & Benchmark Suite](docs/guide/evals-and-stand.md)** and **[BENCHMARKS.md](BENCHMARKS.md)** — 16 tasks, `pydantic-evals`, metrics, and charts.
- **[Hooks & CI Integration](integrations/hooks/README.md)** · **[Firebird 5.0 Official Reference](docs/firebird-5-official-reference.md)** · **[Spec & Dev Log (`docs/`)](docs/README.md)**.

## License
MIT
