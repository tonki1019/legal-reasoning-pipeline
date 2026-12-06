"""Stage 2 — 4-branch contrastive query validator & 5-axis precedent fit scorer.

Prevents confirmation bias in legal RAG by requiring:
1. All 4 query branches — including an explicit `defense_win_query` searching
   for acquittal / exculpatory conditions when the defense account is credited.
2. Equal-density per-charge scoring across a 5-axis, 100-point rubric:
   - Offense / statute match (0-25)
   - Actor / legal status match (0-20)
   - Modus operandi / act structure (0-25)
   - Object / amount / temporal match (0-15)
   - Court-level / doctrinal role (0-15)
   Candidates below 65 points are downgraded to `WEAK_FIT` and cannot serve as
   primary dispositive citations without an explicit `distinguishing` note.
3. Contrastive pairing: at least one adverse (`CONVICTION`) and one exculpatory
   (`ACQUITTAL` / `DISMISSAL`) precedent around the core factual bottleneck.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

AXIS_MAX: dict[str, int] = {
    "statute_match": 25,
    "actor_status": 20,
    "act_structure": 25,
    "object_amount_time": 15,
    "court_role": 15,
}

REQUIRED_QUERY_BRANCHES: tuple[str, ...] = (
    "element_doctrine",
    "fact_pattern",
    "defense_win_query",
    "procedural_query",
)

WEAK_FIT_THRESHOLD = 65
HIGH_FIT_THRESHOLD = 82


@dataclass(frozen=True)
class PrecedentEvaluation:
    precedent_id: str
    court: str
    date: str
    direction: str  # CONVICTION | ACQUITTAL | PARTIAL_ACQUITTAL | DISMISSAL | DOCTRINE
    role_label: str  # BASELINE_DOCTRINE | PRO_CONVICTION | PRO_ACQUITTAL | DEFENSE_WIN | PROCEDURAL
    axis_scores: Mapping[str, int]
    core_doctrine: str
    distinguishing: str
    db_verified_3elem: bool = False
    is_primary_citation: bool = False

    @property
    def total_score(self) -> int:
        return sum(int(self.axis_scores.get(k, 0)) for k in AXIS_MAX)

    @property
    def fit_grade(self) -> str:
        score = self.total_score
        if score >= HIGH_FIT_THRESHOLD:
            return "HIGH"
        if score >= WEAK_FIT_THRESHOLD:
            return "MID"
        return "WEAK_FIT"


@dataclass
class Stage2AuditResult:
    charge_name: str
    passed: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    scored_precedents: list[dict[str, Any]] = field(default_factory=list)
    has_contrastive_pair: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "charge_name": self.charge_name,
            "passed": self.passed,
            "error_count": len(self.errors),
            "warn_count": len(self.warnings),
            "has_contrastive_pair": self.has_contrastive_pair,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "scored_precedents": list(self.scored_precedents),
        }


def validate_four_branch_queries(queries: Mapping[str, str], *, min_chars: int = 12) -> list[str]:
    """Ensure all 4 query branches exist as substantive full statements, not bare keywords."""
    errs: list[str] = []
    for branch in REQUIRED_QUERY_BRANCHES:
        text = str(queries.get(branch) or "").strip()
        if not text:
            errs.append(f"MISSING_QUERY_BRANCH: '{branch}' is required (prevents one-sided retrieval).")
        elif len(text) < min_chars:
            errs.append(
                f"THIN_QUERY_BRANCH: '{branch}' is too short ({len(text)} chars); "
                f"write a full doctrinal or factual question rather than a single noun."
            )
    return errs


def audit_stage2_charge(
    charge_name: str,
    *,
    queries: Mapping[str, str],
    precedents: Iterable[PrecedentEvaluation],
    adjacent_offenses: Iterable[Mapping[str, str]] = (),
    require_contrastive_pair: bool = True,
    min_adjacent_candidates: int = 1,
) -> Stage2AuditResult:
    """Validate retrieval balance, 5-axis scores, 3-element verification, and contrastive pairs."""
    errors = validate_four_branch_queries(queries)
    warnings: list[str] = []
    scored: list[dict[str, Any]] = []

    has_conv = False
    has_acq = False

    for p in precedents:
        for axis, max_val in AXIS_MAX.items():
            if axis not in p.axis_scores:
                errors.append(f"MISSING_AXIS({p.precedent_id}): axis '{axis}' is missing.")
            else:
                v = int(p.axis_scores[axis])
                if v < 0 or v > max_val:
                    errors.append(
                        f"INVALID_AXIS_RANGE({p.precedent_id}): '{axis}'={v} must be in [0, {max_val}]."
                    )

        if not p.db_verified_3elem:
            errors.append(
                f"UNVERIFIED_PRECEDENT({p.precedent_id}): must pass 3-element DB verification "
                f"(court + decision date + ID) before entering Stage 2 output."
            )

        if not p.distinguishing.strip():
            errors.append(
                f"MISSING_DISTINGUISHING({p.precedent_id}): every cited precedent must explain "
                f"structural similarities/differences against the target facts."
            )

        grade = p.fit_grade
        if grade == "WEAK_FIT" and p.is_primary_citation:
            errors.append(
                f"WEAK_FIT_PRIMARY({p.precedent_id}): score {p.total_score}/100 (< {WEAK_FIT_THRESHOLD}) "
                f"cannot be marked as a primary citation; downgrade to reference doctrine only."
            )
        elif grade == "WEAK_FIT":
            warnings.append(
                f"WEAK_FIT_NOTE({p.precedent_id}): score {p.total_score}/100 — retain only for narrow doctrine."
            )

        if p.direction == "CONVICTION":
            has_conv = True
        elif p.direction in {"ACQUITTAL", "PARTIAL_ACQUITTAL", "DISMISSAL"}:
            has_acq = True

        scored.append(
            {
                "precedent_id": p.precedent_id,
                "court": p.court,
                "date": p.date,
                "direction": p.direction,
                "role_label": p.role_label,
                "total_score": p.total_score,
                "fit_grade": grade,
                "core_doctrine": p.core_doctrine,
                "distinguishing": p.distinguishing,
            }
        )

    has_pair = has_conv and has_acq
    if require_contrastive_pair and not has_pair:
        errors.append(
            f"MISSING_CONTRASTIVE_PAIR({charge_name}): include both a conviction and an "
            f"acquittal/dismissal precedent around the decisive bottleneck."
        )

    adj_list = list(adjacent_offenses)
    if len(adj_list) < min_adjacent_candidates:
        warnings.append(
            f"ADJACENT_OFFENSE_CHECK({charge_name}): consider at least {min_adjacent_candidates} "
            f"fallback/adjacent offense candidate(s) in case the primary charge fails."
        )

    return Stage2AuditResult(
        charge_name=charge_name,
        passed=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        scored_precedents=scored,
        has_contrastive_pair=has_pair,
    )
