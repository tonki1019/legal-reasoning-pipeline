"""End-to-end Stage 1 -> 1.5 -> 2 -> 3 -> 4 structural audit & Markdown renderer."""
from __future__ import annotations

from datetime import date
import json
from pathlib import Path
from typing import Any, Mapping

from legal_reasoning_pipeline.element_gate import (
    BottleneckBranch,
    ElementRow,
    Stage3UnitEvaluation,
    StatementCredibility,
    audit_stage3_unit,
)
from legal_reasoning_pipeline.precedent_scoring import (
    PrecedentEvaluation,
    audit_stage2_charge,
)
from legal_reasoning_pipeline.procedural_gate import (
    ActAmount,
    OffenseRule,
    evaluate_procedural_gate,
)

# Forbidden words inside Stage 1 pure-fact output (prevents premature legal conclusions).
STAGE1_LEGAL_CONCLUSION_TERMS: tuple[str, ...] = (
    "REFER_PROSECUTION",
    "NO_CRIME_ESTABLISHED",
    "INSUFFICIENT_EVIDENCE",
    "guilty",
    "송치 의견",
    "불송치 의견",
    "범죄 성립",
)


def audit_stage1_facts(stage1: Mapping[str, Any]) -> list[str]:
    """Ensure Stage 1 separates entity identities, tracks doc counts, and avoids legal verdicts."""
    errors: list[str] = []
    entities = stage1.get("entities") or []
    if not entities:
        errors.append("STAGE1_NO_ENTITIES: declare structured entity records with unique entity_id.")
    seen_ids: set[str] = set()
    for ent in entities:
        eid = str(ent.get("entity_id") or "").strip()
        if not eid:
            errors.append("STAGE1_EMPTY_ENTITY_ID: every entity requires an entity_id.")
        elif eid in seen_ids:
            errors.append(f"STAGE1_DUPLICATE_ENTITY_ID: '{eid}'.")
        seen_ids.add(eid)

    acts = stage1.get("acts") or []
    if not acts:
        errors.append("STAGE1_NO_ACTS: decompose events into discrete per-occurrence act objects.")

    doc_counts = stage1.get("document_counts")
    if not isinstance(doc_counts, Mapping) or not doc_counts:
        errors.append("STAGE1_MISSING_DOC_COUNTS: record explicit document counts (use 0 when absent).")

    serialized = json.dumps(stage1, ensure_ascii=False)
    for term in STAGE1_LEGAL_CONCLUSION_TERMS:
        if term.lower() in serialized.lower():
            errors.append(
                f"STAGE1_PREMATURE_LEGAL_VERDICT: term '{term}' found in Stage 1 forensic fact layer."
            )
    return errors


def validate_bundle(bundle: Mapping[str, Any]) -> dict[str, Any]:
    """Run deterministic structural validation across Stages 1, 1.5, 2, 3, and Stage 4 summary."""
    stage1_errors = audit_stage1_facts(bundle.get("stage1") or {})

    # Stage 1.5 procedural gates
    proc_results: list[dict[str, Any]] = []
    for item in bundle.get("stage1_5") or []:
        r = item["rule"]
        rule = OffenseRule(
            code=r["code"],
            display_name=r["display_name"],
            statute_ref=r["statute_ref"],
            penalty_tier=r["penalty_tier"],
            prosecution_condition=r.get("prosecution_condition", "NONE"),
            amendment_effective_date=r.get("amendment_effective_date"),
            prior_law_condition=r.get("prior_law_condition"),
            prior_law_summary=r.get("prior_law_summary", ""),
            amended_law_summary=r.get("amended_law_summary", ""),
            aggravated_threshold_krw=r.get("aggravated_threshold_krw"),
        )
        acts = [ActAmount(a["act_id"], int(a["amount_krw"]), a["group_id"]) for a in item.get("acts", [])]
        res = evaluate_procedural_gate(
            rule,
            act_date=date.fromisoformat(item["act_date"]),
            eval_date=date.fromisoformat(item["eval_date"]),
            complaint_filed=item.get("complaint_filed"),
            complaint_within_window=item.get("complaint_within_window"),
            victim_withdrew_intent=item.get("victim_withdrew_intent"),
            acts=acts,
        )
        proc_results.append(res.to_dict())

    # Stage 2 per-charge doctrine & contrastive precedent scoring (equal density check!)
    stage2_results: list[dict[str, Any]] = []
    stage2_charges: set[str] = set()
    for ch in bundle.get("stage2") or []:
        cname = str(ch["charge_name"])
        stage2_charges.add(cname)
        precs = [
            PrecedentEvaluation(
                precedent_id=p["precedent_id"],
                court=p["court"],
                date=p["date"],
                direction=p["direction"],
                role_label=p["role_label"],
                axis_scores=p["axis_scores"],
                core_doctrine=p["core_doctrine"],
                distinguishing=p["distinguishing"],
                db_verified_3elem=bool(p.get("db_verified_3elem", False)),
                is_primary_citation=bool(p.get("is_primary_citation", False)),
            )
            for p in ch.get("precedents", [])
        ]
        res2 = audit_stage2_charge(
            cname,
            queries=ch.get("queries") or {},
            precedents=precs,
            adjacent_offenses=ch.get("adjacent_offenses") or (),
            require_contrastive_pair=bool(ch.get("require_contrastive_pair", True)),
        )
        stage2_results.append(res2.to_dict())

    declared_charges = {str(c) for c in bundle.get("declared_charges") or []}
    missing_charges = sorted(declared_charges - stage2_charges)
    density_errors = [
        f"EQUAL_DENSITY_VIOLATION: declared charge '{mc}' has no full Stage 2 worker output."
        for mc in missing_charges
    ]

    # Stage 3 element gates & single disposition axis
    stage3_results: list[dict[str, Any]] = []
    for u in bundle.get("stage3") or []:
        unit = Stage3UnitEvaluation(
            unit_id=u["unit_id"],
            charge_name=u["charge_name"],
            mens_rea_anchor=u.get("mens_rea_anchor", ""),
            non_transfer_declaration=u.get("non_transfer_declaration", ""),
            elements=[
                ElementRow(
                    element_name=e["element_name"],
                    category=e["category"],
                    status=e["status"],
                    pro_facts=tuple(e.get("pro_facts") or ()),
                    con_facts=tuple(e.get("con_facts") or ()),
                    evidence_refs=tuple(e.get("evidence_refs") or ()),
                    inferred_from_elements=tuple(e.get("inferred_from_elements") or ()),
                )
                for e in u.get("elements", [])
            ],
            statements=[
                StatementCredibility(
                    speaker_id=s["speaker_id"],
                    statement_id=s["statement_id"],
                    slots=s.get("slots") or {},
                    digital_admissibility_verified=bool(s.get("digital_admissibility_verified", True)),
                    holistic_person_score=s.get("holistic_person_score"),
                )
                for s in u.get("statements", [])
            ],
            bottlenecks=[
                BottleneckBranch(
                    unmet_element=b["unmet_element"],
                    evidence_target=b["evidence_target"],
                    fact_to_verify=b["fact_to_verify"],
                    disposition_if_confirmed=b["disposition_if_confirmed"],
                    disposition_if_unconfirmed=b["disposition_if_unconfirmed"],
                )
                for b in u.get("bottlenecks", [])
            ],
            disposition_axis=u.get("disposition_axis", ""),
            flip_conditions=list(u.get("flip_conditions") or []),
        )
        stage3_results.append(audit_stage3_unit(unit).to_dict())

    # Stage 4 closing decisive-variable check
    stage4_errors: list[str] = []
    closing = str((bundle.get("stage4") or {}).get("decisive_variable_sentence") or "").strip()
    if not closing:
        stage4_errors.append(
            "STAGE4_MISSING_DECISIVE_VARIABLE: final output must end with a single decisive-variable sentence."
        )
    red_team = (bundle.get("stage4") or {}).get("red_team_vulnerabilities") or []
    if not red_team:
        stage4_errors.append(
            "STAGE4_MISSING_RED_TEAM: include adversarial appeal/review vulnerabilities before finalizing."
        )

    total_errors = (
        len(stage1_errors)
        + len(density_errors)
        + sum(r["error_count"] for r in stage2_results)
        + sum(r["error_count"] for r in stage3_results)
        + len(stage4_errors)
    )
    return {
        "passed": total_errors == 0,
        "total_error_count": total_errors,
        "stage1_errors": stage1_errors,
        "stage1_5": proc_results,
        "equal_density_errors": density_errors,
        "stage2": stage2_results,
        "stage3": stage3_results,
        "stage4_errors": stage4_errors,
    }


def render_markdown_summary(bundle: Mapping[str, Any], report: Mapping[str, Any]) -> str:
    """Render an 8-column precedent comparison table & Stage 3 summary in Markdown."""
    lines: list[str] = [
        f"# Structural Analysis Summary — {bundle.get('case_label', 'Synthetic Example')}",
        "",
        f"- **Audit status**: `{'PASS' if report['passed'] else 'FAIL'}` (`{report['total_error_count']}` error(s))",
        "",
    ]

    for u in bundle.get("stage3") or []:
        lines.extend(
            [
                f"## Unit `{u['unit_id']}` · {u['charge_name']}",
                f"- **Single disposition axis**: `{u['disposition_axis']}`",
                f"- **Mens rea temporal anchor**: {u['mens_rea_anchor']}",
                f"- **Non-transferability lock**: {u['non_transfer_declaration']}",
                "",
                "| Category | Element | Status | Supporting (`pro`) | Opposing (`con`) |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for e in u.get("elements", []):
            pro = "; ".join(e.get("pro_facts") or ["(none)"])
            con = "; ".join(e.get("con_facts") or ["(none)"])
            lines.append(f"| {e['category']} | {e['element_name']} | `{e['status']}` | {pro} | {con} |")
        lines.append("")

    for ch in report.get("stage2") or []:
        lines.extend(
            [
                f"## 8-Column Precedent Matrix · {ch['charge_name']}",
                "",
                "| Label | Court | Date | ID | Direction | Fit (100) | Core Doctrine | Distinguishing |",
                "| --- | --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for p in ch.get("scored_precedents", []):
            lines.append(
                f"| {p['role_label']} | {p['court']} | {p['date']} | {p['precedent_id']} | "
                f"{p['direction']} | {p['total_score']} ({p['fit_grade']}) | "
                f"{p['core_doctrine']} | {p['distinguishing']} |"
            )
        lines.append("")

    closing = str((bundle.get("stage4") or {}).get("decisive_variable_sentence") or "").strip()
    if closing:
        lines.append(f"**Decisive variable**: {closing}")
    return "\n".join(lines) + "\n"


def validate_file(path: Path) -> dict[str, Any]:
    bundle = json.loads(Path(path).read_text(encoding="utf-8"))
    return validate_bundle(bundle)
