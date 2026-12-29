# Model & Evaluation Environment Notes (`evals`)

Records target models and testbed details for Stage 5 (Eval Harness) and live Firebird Conf 2027 conference demos.

## RedCode (RED SOFT)
- **Available model:** `Qwen/Qwen3.8-27B-FP8` (`redsoft/Qwen/Qwen3.8-27B-FP8`)
- **Target harness profile:** `guided` (full `skills/firebird-*` pack + step-by-step `AGENTS.md` + `fb_validate_and_explain` loop), compared directly against `baseline`.
- **Engineering significance (Token Budget):** a 27B FP8 model is a prime open-weight benchmark target where a compact 8-tool MCP surface and concise skills (<= 250 lines) prevent *context rot* and unlock frontier-grade Firebird SQL accuracy (**37.5% -> 93.8% Exact Result**).
