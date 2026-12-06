"""Stage 3 — Statutory element gate, non-transferability lock, and disposition axis.

Encodes five core safeguards against common LLM legal-reasoning fallacies:
1. Objective (actus reus) vs. subjective (mens rea) separation per act unit.
2. Non-transferability lock (요건 간 인정 전이 차단): establishing one element
   (e.g., internal policy breach) must never auto-establish another (e.g., intent).
3. Temporal anchor lock: mens rea must be evaluated *as of* a declared moment
   (e.g., time of contract/transfer), avoiding hindsight bias from later default.
4. Statement-level 5-slot credibility evaluation (no holistic person-scoring!).
5. Single disposition-axis enforcement: strictly distinguishes *no legal crime
   category* (`NO_CRIME_ESTABLISHED` / 범죄인정안됨) from *evidentiary gap*
   (`INSUFFICIENT_EVIDENCE` / 증거불충분) and bans hedged dual labels.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any, Iterable, Mapping

ALLOWED_DISPOSITIONS: frozenset[str] = frozenset(
    {
        "REFER_PROSECUTION",       # 송치
        "NO_CRIME_ESTABLISHED",    # 불송치(혐의없음·범죄인정안됨) — legal category absent
        "INSUFFICIENT_EVIDENCE",   # 불송치(혐의없음·증거불충분) — evidentiary gap
        "JUSTIFIED_OR_EXCUSED",    # 죄가안됨 — illegality/culpability negated
        "NO_PROSECUTION_RIGHT",    # 공소권없음 — SOL expired / missing complaint / withdrawal
        "PROCEDURAL_DISMISSAL",    # 각하 — formal threshold failure
        "SUSPENDED_INVESTIGATION", # 수사중지
    }
)

ELEMENT_STATUSES: frozenset[str] = frozenset({"MET", "UNMET_LEGAL", "UNMET_EVIDENCE", "PENDING"})

CREDIBILITY_SLOTS: tuple[str, ...] = (
    "consistency",             # 일관성
    "specificity",             # 구체성
    "empirical_plausibility",  # 경험칙 부합
    "fabrication_motive",      # 허위 동기
    "objective_corroboration", # 객관 자료 부합
)

HEDGED_DISPOSITION_RE = re.compile(r"(경계|/|~|\bor\b|between|borderline)", re.IGNORECASE)


@dataclass(frozen=True)
class ElementRow:
    element_name: str
    category: str  # OBJECTIVE | SUBJECTIVE
    status: str    # MET | UNMET_LEGAL | UNMET_EVIDENCE | PENDING
    pro_facts: tuple[str, ...]
    con_facts: tuple[str, ...]
    evidence_refs: tuple[str, ...] = ()
    inferred_from_elements: tuple[str, ...] = ()  # Must stay empty — catches auto-transfer bugs!


@dataclass(frozen=True)
class StatementCredibility:
    speaker_id: str
    statement_id: str
    slots: Mapping[str, str]
    digital_admissibility_verified: bool = True
    holistic_person_score: float | None = None  # Prohibited — must remain None.


@dataclass(frozen=True)
class BottleneckBranch:
    unmet_element: str
    evidence_target: str
    fact_to_verify: str
    disposition_if_confirmed: str
    disposition_if_unconfirmed: str


@dataclass
class Stage3UnitEvaluation:
    unit_id: str
    charge_name: str
    mens_rea_anchor: str
    non_transfer_declaration: str
    elements: list[ElementRow]
    statements: list[StatementCredibility]
    bottlenecks: list[BottleneckBranch]
    disposition_axis: str
    flip_conditions: list[str] = field(default_factory=list)


@dataclass
class Stage3AuditResult:
    unit_id: str
    charge_name: str
    passed: bool
    disposition_axis: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "unit_id": self.unit_id,
            "charge_name": self.charge_name,
            "disposition_axis": self.disposition_axis,
            "passed": self.passed,
            "error_count": len(self.errors),
            "warn_count": len(self.warnings),
            "errors": list(self.errors),
            "warnings": list(self.warnings),
        }


def audit_stage3_unit(unit: Stage3UnitEvaluation) -> Stage3AuditResult:
    """Audit a single act × charge unit for structural legal-reasoning invariants."""
    errors: list[str] = []
    warnings: list[str] = []

    # 1. Temporal reference anchor for mens rea
    if not unit.mens_rea_anchor.strip():
        errors.append(
            "MISSING_TEMPORAL_ANCHOR: declare the exact time point at which intent/knowledge is evaluated "
            "(prevents hindsight bias)."
        )

    # 2. Non-transferability declaration
    if not unit.non_transfer_declaration.strip():
        errors.append(
            "MISSING_NON_TRANSFER_DECLARATION: explicitly state that proving one element does not "
            "automatically prove another."
        )

    # 3. Objective / subjective separation + paired pro/con + transfer check
    has_obj = False
    has_subj = False
    statuses: set[str] = set()
    for row in unit.elements:
        if row.category == "OBJECTIVE":
            has_obj = True
        elif row.category == "SUBJECTIVE":
            has_subj = True
        else:
            errors.append(f"INVALID_ELEMENT_CATEGORY({row.element_name}): '{row.category}'.")

        if row.status not in ELEMENT_STATUSES:
            errors.append(f"INVALID_ELEMENT_STATUS({row.element_name}): '{row.status}'.")
        else:
            statuses.add(row.status)

        if not row.pro_facts and not row.con_facts:
            errors.append(f"EMPTY_ELEMENT_FACTS({row.element_name}): provide facts or mark gaps explicitly.")
        elif row.status == "MET" and not row.con_facts:
            warnings.append(
                f"ONE_SIDED_ELEMENT({row.element_name}): marked MET without noting opposing facts/explanations."
            )

        if row.inferred_from_elements:
            errors.append(
                f"ILLEGAL_ELEMENT_TRANSFER({row.element_name}): auto-inferred from "
                f"{list(row.inferred_from_elements)}. Evaluate independent proof instead."
            )

    if not has_obj or not has_subj:
        errors.append(
            "MISSING_ACTUS_MENS_SEPARATION: element gate must include both OBJECTIVE and SUBJECTIVE rows."
        )

    # 4. Statement-level 5-slot credibility (never score the whole person!)
    for st in unit.statements:
        if st.holistic_person_score is not None:
            errors.append(
                f"HOLISTIC_PERSON_SCORE_BANNED({st.speaker_id}): evaluate specific statements across "
                f"5 slots rather than assigning a numeric trustworthiness score to a person."
            )
        for slot in CREDIBILITY_SLOTS:
            val = str(st.slots.get(slot) or "").strip()
            if not val:
                errors.append(
                    f"BLANK_CREDIBILITY_SLOT({st.statement_id}): missing '{slot}' "
                    f"(use 'no record' if unavailable)."
                )
        if not st.digital_admissibility_verified:
            warnings.append(
                f"UNVERIFIED_DIGITAL_EVIDENCE({st.statement_id}): do not close subjective intent "
                f"solely on unauthenticated digital excerpts."
            )

    # 5. Single disposition-axis consistency check
    axis = unit.disposition_axis.strip()
    if HEDGED_DISPOSITION_RE.search(axis) or axis not in ALLOWED_DISPOSITIONS:
        errors.append(
            f"INVALID_OR_HEDGED_DISPOSITION('{axis}'): pick exactly ONE disposition axis from "
            f"{sorted(ALLOWED_DISPOSITIONS)}; place alternate outcomes in 'flip_conditions'."
        )
    else:
        # Enforce strict coherence between element status and NO_CRIME_ESTABLISHED vs INSUFFICIENT_EVIDENCE
        if axis == "REFER_PROSECUTION" and ({"UNMET_LEGAL", "UNMET_EVIDENCE"} & statuses):
            errors.append(
                "DISPOSITION_ELEMENT_CONFLICT: cannot select REFER_PROSECUTION while an element is UNMET."
            )
        if axis == "NO_CRIME_ESTABLISHED" and "UNMET_LEGAL" not in statuses:
            errors.append(
                "DISPOSITION_AXIS_MISMATCH: NO_CRIME_ESTABLISHED (범죄인정안됨) requires an element "
                "lacking legal category (UNMET_LEGAL). If it is an evidentiary gap, use INSUFFICIENT_EVIDENCE."
            )
        if axis == "INSUFFICIENT_EVIDENCE" and "UNMET_LEGAL" in statuses and "UNMET_EVIDENCE" not in statuses:
            errors.append(
                "DISPOSITION_AXIS_MISMATCH: all failures are UNMET_LEGAL; use NO_CRIME_ESTABLISHED "
                "instead of INSUFFICIENT_EVIDENCE (증거불충분)."
            )

    # 6. Bidirectional bottleneck branches required whenever disposition is not fully closed by law
    if axis in {"INSUFFICIENT_EVIDENCE", "SUSPENDED_INVESTIGATION"} and not unit.bottlenecks:
        errors.append(
            f"MISSING_BOTTLENECK_BRANCH: '{axis}' must specify 1-2 decisive bottlenecks with "
            f"bidirectional outcome branches."
        )
    for b in unit.bottlenecks:
        if b.disposition_if_confirmed not in ALLOWED_DISPOSITIONS or b.disposition_if_unconfirmed not in ALLOWED_DISPOSITIONS:
            errors.append(
                f"INVALID_BOTTLENECK_OUTCOME({b.unmet_element}): branch outcomes must be valid single axes."
            )
        if not all([b.evidence_target.strip(), b.fact_to_verify.strip()]):
            errors.append(
                f"INCOMPLETE_BOTTLENECK({b.unmet_element}): fill both evidence_target and fact_to_verify."
            )

    return Stage3AuditResult(
        unit_id=unit.unit_id,
        charge_name=unit.charge_name,
        passed=len(errors) == 0,
        disposition_axis=axis,
        errors=errors,
        warnings=warnings,
    )
