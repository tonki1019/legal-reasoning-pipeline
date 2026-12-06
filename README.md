# legal-reasoning-pipeline

**Deterministic 4-stage structural framework & invariant validator for Korean criminal-law AI reasoning.**

Most legal AI demos dump documents into a vector database and ask an LLM for an opinion. In real criminal-law analysis, that single-pass pattern systematically fails — blending unproven facts with legal conclusions, suffering hindsight bias on intent, skipping exculpatory precedents, summing independent offenses into aggravated thresholds, or hedging with vague dual outcomes.

`legal-reasoning-pipeline` encodes the **multi-stage legal reasoning architecture** distilled from a larger private Korean analysis system (~28K LOC, 83 test files) into a **zero-dependency Python 3.10+ open-source validator** with 100% synthetic examples.

> **Companion MCP Toolkit**: Pair with [**grok-verify-mcp**](https://github.com/tonki1019/grok-verify-mcp) for local reversible PII masking, citation-registry/overruled-authority graph checks, numeric/table diff guards, and Grok Build CLI stdio MCP integration.

## Why Naive Legal RAG Fails — And How This Pipeline Fixes It

| Common LLM Failure Mode | Deterministic Invariant Enforced Here | Module |
|---|---|---|
| Premature verdict inside fact extraction | **Hard stage-bleeding ban** — rejects legal conclusions inside Stage 1 JSON | `validator.py` |
| Hallucinated statute of limitations or wrong law version | **Exact SOL & `tempus regit actum` (행위시법) calculator** over CPA Art. 249(1) tiers & amendment cutoffs | `procedural_gate.py` |
| Illegal aggregation of separate offenses | **Concurrent-offense guard** — never sums independent offenses (`실체적 경합`) to hit an aggravated threshold | `procedural_gate.py` |
| One-sided confirmation-bias precedent search | **Mandatory 4-branch query check**, including `defense_win_query` (exculpatory/acquittal theory) | `precedent_scoring.py` |
| Citing loosely matched precedents | **5-axis 100-point fit rubric** (25/20/25/15/15); scores `< 65` blocked as primary citations + mandatory `distinguishing` | `precedent_scoring.py` |
| Skipping ancillary charges | **Equal-density check** — every declared charge requires full Stage 2 output | `validator.py` |
| Auto-transferring proof across elements | **Non-transferability lock (`요건 간 인정 전이 차단`)** + separate objective (*actus reus*) & subjective (*mens rea*) rows | `element_gate.py` |
| Scoring a person's overall trustworthiness | **5-slot statement-level credibility** (`consistency`, `specificity`, `empirical_plausibility`, `fabrication_motive`, `objective_corroboration`); holistic person scores rejected | `element_gate.py` |
| Confusing legal absence vs. proof gap / hedging | **Single disposition-axis lock** — bans dual hedged labels and enforces `NO_CRIME_ESTABLISHED` (`범죄인정안됨`) vs. `INSUFFICIENT_EVIDENCE` (`증거불충분`) | `element_gate.py` |

## 4-Stage Architecture

```mermaid
flowchart TD
    S0["Raw Case Record (Masked Locally)"] --> S1["Stage 1: Forensic Fact Structuring\n(Entity disambiguation, per-act units, page offsets,\ndigital admissibility precheck, verbatim contradictions)\nHARD BAN: No legal conclusions"]
    S1 --> S15["Stage 1.5: Deterministic Procedural Gate (Python)\n(SOL Art. 249 tiers, tempus regit actum cutoffs,\ncomplaint/withdrawal gates, concurrency threshold guard)"]
    S15 --> S2["Stage 2: Per-Charge Equal-Density Doctrine Worker\n(4-branch queries incl. defense_win_query,\n3-element DB verification, 5-axis 100pt rerank,\nconviction vs. acquittal contrastive pairs)"]
    S2 --> S3["Stage 3: Element Gate & Disposition Axis\n(Objective vs. subjective split, temporal intent anchor,\nnon-transferability lock, 5-slot statement credibility,\nbidirectional bottleneck, single disposition axis)"]
    S3 --> S4["Stage 4: Mode-Based Synthesis + Red-Team\n(8-column precedent matrix, 3-tier rebuttal table,\nappeal/review vulnerabilities, 1-sentence decisive variable)"]
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the complete doctrinal rationale (including bilingual Korean/English legal terminology).

## Quick Start

Requires **Python 3.10+** — zero third-party runtime dependencies.

### Validate the Included Synthetic Case (Commercial Default vs. Fraud Boundary)

```bash
PYTHONPATH=src python -m legal_reasoning_pipeline validate \
  --input examples/synthetic_contract_vs_fraud.json \
  --markdown summary.md
```

### Run the Deterministic Procedural Gate CLI

```bash
PYTHONPATH=src python -m legal_reasoning_pipeline procedural \
  --code FRAUD_DEMO \
  --name "Contract Fraud (Example)" \
  --statute "Criminal Act Art. 347(1)" \
  --tier IMPRISONMENT_GE_10Y \
  --act-date 2023-04-15 \
  --eval-date 2026-12-06 \
  --cutoff 2025-12-23
```

### Editable Install

```bash
pip install -e .
legal-reasoning-pipeline --help
```

## Running Tests

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
# or
pytest
```

## Disclaimer & Scope

- **100% Synthetic Examples**: Every entity name, amount, date, and precedent ID (`SYN-...`) in this repository is purely fictional. No real case records, personal data, or third-party proprietary corpora are included.
- **Not Legal Advice**: Statutory tier tables and rule records are provided as an engineering reference. Always verify current statute text, effective dates, and judicial decisions against official government registries.

## License

MIT — see [LICENSE](LICENSE).
