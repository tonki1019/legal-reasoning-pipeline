# Legal Reasoning Pipeline — Architecture Deep Dive

This document explains the structural separation behind the 4-stage + deterministic-gate design used to keep LLM-assisted Korean criminal-law analysis auditable, falsifiable, and resistant to common legal reasoning errors.

## Design Principles

1. **Separate observation from judgment**: LLMs that extract facts and render legal conclusions in the same pass retroactively distort facts to fit an intuitive conclusion.
2. **Offload arithmetic and legal boundary rules to deterministic code**: LLMs should never guess leap-year statute-of-limitations dates, amendment cutoff regimes, or aggravated economic thresholds.
3. **Force adversarial balance structurally**: Retrieval prompts and tables must explicitly seek *why the defense could win*, not just why a charge might apply.
4. **Refuse probabilistic scoring of humans**: Credibility belongs to *specific statements* evaluated against record corroboration, never to a single numeric score on a person.

---

## Stage-by-Stage Specification

### Stage 1 — Forensic Fact & Contradiction Extraction (`사실·모순 구조화`)
- **Explicit document inventory**: Count each category (`complaint`, `statements`, `contracts`, `ledger`, `messages`); record `0` explicitly rather than guessing non-existence (`"0 records" != "never happened"`).
- **Entity disambiguation (`distinct_from`)**: Separate individuals with similar names or distinct roles into unique `entity_id`s.
- **Per-occurrence decomposition (`회차·행위 분해`)**: Represent multi-installment transactions, posts, or statements as discrete objects rather than lumping them together.
- **Digital evidence admissibility pre-check (`전자정보 증거능력 선결`)**: Inspect authenticity, hash/integrity, and hearsay posture of screenshots/excerpts *before* evaluating credibility.
- **Hard ban**: No statutory qualification, culpability opinion, or disposition recommendation.

### Stage 1.5 — Deterministic Procedural & Temporal Gate (`절차·행위시법 게이트`)
- **Tempus regit actum (`행위시법`, Criminal Act Art. 1(1))**: Compare `act_date` against configurable statutory amendment cutoffs (`PRIOR_LAW` vs. `CURRENT_LAW` vs. `CURRENT_EQUALS_ACT_TIME`). Handles prosecution-condition regime changes (e.g., an offense that formerly barred prosecution against victim's will before an amendment cutoff).
- **Statute of limitations (`공소시효`, CPA Art. 249(1) tiers)**: Maps penalty tier -> statutory years -> exact expiry date (with leap-year clamping).
- **Prosecution conditions (`소송조건`)**: Evaluates complaint-dependent (`친고죄`) and anti-intent (`반의사불벌죄`) flags separately from substantive merits.
- **Concurrency aggregation guard (`죄수·합산 차단`)**: Groups acts by `group_id` (continuous single offense, `포괄일죄`). Independent concurrent groups (`실체적 경합`) are **never** summed together to trigger an aggravated economic threshold.

### Stage 2 — Per-Charge Equal-Density Doctrine & Precedent Worker (`죄명별 법리·판례`)
- **Equal density across all declared charges**: Ancillary/secondary charges cannot be collapsed into 1–2 casual lines.
- **4-Branch Parallel Query Formulation** (full analytical statements, not bare keywords):
  1. `element_doctrine`: Statutory element standard
  2. `fact_pattern`: Modus operandi, actor status, and amount structure
  3. **`defense_win_query` (mandatory)**: Conditions under which crediting the defense account results in acquittal, civil-only liability, or dismissal
  4. `procedural_query`: Offense count, threshold aggregation, or procedural bars
- **5-Axis 100-Point Precedent Fit Reranking**:
  - `statute_match` (0–25)
  - `actor_status` (0–20)
  - `act_structure` (0–25)
  - `object_amount_time` (0–15)
  - `court_role` (0–15)
  - Scores `< 65` are classified `WEAK_FIT` and **blocked** from being primary dispositive citations.
- **Mandatory Contrastive Pairs + `Distinguishing`**: Pair conviction vs. acquittal/dismissal decisions around the core bottleneck, with an explicit structural difference statement for every entry.
- **Adjacent / Lesser-Included Offense Matrix (`인접·하강 죄명`)**: Record fallback statutory candidates when the primary charge fails.

### Stage 3 — Element Gate & Single Disposition-Axis Determination (`구성요건·단일 처분축`)
- **Fixed temporal anchor (`판단 시점 고정`)**: e.g., *"Evaluate deception and intent strictly as of the 2024-03-10 advance payment date, not using hindsight from the 2024-08 supplier insolvency."*
- **Objective vs. subjective split**: Separate *actus reus* (`OBJECTIVE`) rows from *mens rea* (`SUBJECTIVE`) rows, pairing supporting (`pro_facts`) and opposing (`con_facts`) evidence on every row.
- **Non-transferability lock (`요건 간 인정 전이 차단`)**: Proving one element (e.g., omitted internal approval, unpaid balance, publicity) cannot automatically populate another element (e.g., fraudulent intent, breach-of-trust mens rea, defamation purpose).
- **5-Slot Statement Credibility (`진술 신빙성 5칸`)**:
  - `consistency` (`일관성`)
  - `specificity` (`구체성`)
  - `empirical_plausibility` (`경험칙`)
  - `fabrication_motive` (`허위동기`)
  - `objective_corroboration` (`객관부합`)
  - Holistic numeric person-level trustworthiness scores are explicitly prohibited.
- **Bidirectional Bottleneck Branching**: Name the top 1–2 decisive unmet elements with target evidence, fact to verify, outcome if confirmed, and outcome if unconfirmed.
- **Single Disposition-Axis Lock (`단일 처분축`)**:
  - Bans hedged dual labels (`"borderline"`, `"A / B"`, `"A~B"`).
  - Strictly distinguishes `NO_CRIME_ESTABLISHED` (`범죄인정안됨` — legal category missing, `UNMET_LEGAL`) from `INSUFFICIENT_EVIDENCE` (`증거불충분` — proof gap, `UNMET_EVIDENCE`).
  - Alternate outcomes belong strictly in `flip_conditions`.

### Stage 4 — Mode-Based Synthesis & Red-Team Defense (`실무 산출 + 역공 방어`)
Supports three output modes over the exact same verified Stage 1–3 JSON state:
- **Mode A (`PLAN`)**: Preservation windows, threshold matrix, prioritized evidence collection list.
- **Mode B (`EXAMINATION`)**: 3-column rebuttal matrix (`expected_defense | follow_up_question | exhibit_page`) explicitly testing `defense_win_query` precedents.
- **Mode C (`REPORT`)**: Conclusion-first summary, 8-column precedent matrix, Red-Team counter-argument defense block (top 3 review/appeal vulnerabilities + evidentiary gaps), and a **mandatory single closing sentence stating the decisive variable**.
