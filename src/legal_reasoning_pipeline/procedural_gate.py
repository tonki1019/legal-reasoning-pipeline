"""Stage 1.5 — Deterministic procedural, temporal-law, and aggregation gates.

Removes fragile LLM date/threshold arithmetic from legal analysis by computing
statute-of-limitations expiry, tempus regit actum (law at time of act) cutoffs,
prosecution conditions, and concurrent-offense aggregation limits in Python.

Educational / engineering framework only — verify statutory text and effective
dates against official government registries before any real-world use.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Iterable

# Korean Criminal Procedure Act Art. 249(1) statutory penalty-tier mapping (years).
PENALTY_TIER_SOL_YEARS: dict[str, tuple[str, int]] = {
    "CAPITAL": ("CPA Art. 249(1)(1)", 25),
    "LIFE": ("CPA Art. 249(1)(2)", 15),
    "IMPRISONMENT_GE_10Y": ("CPA Art. 249(1)(3)", 10),
    "IMPRISONMENT_LT_10Y": ("CPA Art. 249(1)(4)", 7),
    "IMPRISONMENT_LT_5Y_OR_FINE": ("CPA Art. 249(1)(5)", 5),
    "QUALIFICATION_GE_5Y": ("CPA Art. 249(1)(6)", 3),
    "MINOR": ("CPA Art. 249(1)(7)", 1),
}


@dataclass(frozen=True)
class OffenseRule:
    """Data-driven offense rule with configurable amendment boundary."""

    code: str
    display_name: str
    statute_ref: str
    penalty_tier: str
    prosecution_condition: str = "NONE"  # NONE | COMPLAINT_REQUIRED | NO_PROSECUTION_AGAINST_WILL
    amendment_effective_date: str | None = None  # YYYY-MM-DD (tempus regit actum cutoff)
    prior_law_condition: str | None = None
    prior_law_summary: str = ""
    amended_law_summary: str = ""
    aggravated_threshold_krw: int | None = None


@dataclass(frozen=True)
class ActAmount:
    act_id: str
    amount_krw: int
    group_id: str  # Acts sharing a group_id form a single continuous offense (포괄일죄).


@dataclass
class ProceduralGateResult:
    offense_code: str
    act_date: str
    eval_date: str
    applicable_law_regime: str  # PRIOR_LAW | CURRENT_LAW | CURRENT_EQUALS_ACT_TIME
    sol_basis: str
    sol_years: int
    sol_expiry_date: str
    sol_expired: bool
    applicable_condition: str
    condition_satisfied: bool | None
    condition_note: str
    aggregation_mode: str = "NONE"
    max_single_group_krw: int = 0
    aggravated_threshold_met: bool | None = None
    hard_constraints: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "offense_code": self.offense_code,
            "act_date": self.act_date,
            "eval_date": self.eval_date,
            "applicable_law_regime": self.applicable_law_regime,
            "sol_basis": self.sol_basis,
            "sol_years": self.sol_years,
            "sol_expiry_date": self.sol_expiry_date,
            "sol_expired": self.sol_expired,
            "applicable_condition": self.applicable_condition,
            "condition_satisfied": self.condition_satisfied,
            "condition_note": self.condition_note,
            "aggregation_mode": self.aggregation_mode,
            "max_single_group_krw": self.max_single_group_krw,
            "aggravated_threshold_met": self.aggravated_threshold_met,
            "hard_constraints": list(self.hard_constraints),
        }


def _add_years_safe(d: date, years: int) -> date:
    """Add calendar years while safely clamping Feb 29 -> Feb 28 on non-leap years."""
    try:
        return d.replace(year=d.year + years)
    except ValueError:
        return d.replace(year=d.year + years, day=28)


def evaluate_procedural_gate(
    rule: OffenseRule,
    *,
    act_date: date,
    eval_date: date,
    complaint_filed: bool | None = None,
    complaint_within_window: bool | None = None,
    victim_withdrew_intent: bool | None = None,
    acts: Iterable[ActAmount] = (),
) -> ProceduralGateResult:
    """Deterministically evaluate statute of limitations, tempus regit actum,
    prosecution conditions, and per-group aggravated-threshold rules."""
    if rule.penalty_tier not in PENALTY_TIER_SOL_YEARS:
        raise ValueError(f"Unknown penalty_tier: {rule.penalty_tier}")

    constraints: list[str] = []

    # 1. Tempus regit actum (Criminal Act Art. 1(1) principle)
    applicable_condition = rule.prosecution_condition
    if rule.amendment_effective_date:
        cutoff = date.fromisoformat(rule.amendment_effective_date)
        if act_date < cutoff:
            regime = "PRIOR_LAW"
            if rule.prior_law_condition:
                applicable_condition = rule.prior_law_condition
            constraints.append(
                f"Act date {act_date.isoformat()} precedes amendment cutoff {cutoff.isoformat()}; "
                f"evaluate under prior act-time law unless retroactive mitigation applies."
            )
        else:
            regime = "CURRENT_LAW"
            constraints.append(
                f"Act date {act_date.isoformat()} is on/after amendment cutoff {cutoff.isoformat()}; "
                f"amended regime applies."
            )
    else:
        regime = "CURRENT_EQUALS_ACT_TIME"

    # 2. Statute of limitations arithmetic (act completion -> expiry)
    sol_basis, sol_years = PENALTY_TIER_SOL_YEARS[rule.penalty_tier]
    expiry = _add_years_safe(act_date, sol_years)
    sol_expired = eval_date >= expiry
    if sol_expired:
        constraints.append(
            f"Statute of limitations expired on {expiry.isoformat()} ({sol_basis}, {sol_years}y); "
            f"bar substantive merits ruling unless tolling/suspension applies."
        )

    # 3. Prosecution condition gate
    cond_ok: bool | None = True
    cond_note = "No special prosecution condition required."
    if applicable_condition == "COMPLAINT_REQUIRED":
        if complaint_filed is False:
            cond_ok = False
            cond_note = "Complaint-dependent offense (친고죄) lacks a valid victim complaint."
            constraints.append("Missing required complaint -> procedural dismissal axis (공소권없음).")
        elif complaint_within_window is False:
            cond_ok = False
            cond_note = "Complaint filed outside statutory window from offender identification."
            constraints.append("Untimely complaint -> check filing-period exceptions or procedural bar.")
        elif complaint_filed is True and complaint_within_window is True:
            cond_ok = True
            cond_note = "Valid complaint filed within statutory window."
        else:
            cond_ok = None
            cond_note = "Complaint status/timeliness unverified — do not close procedural gate."
    elif applicable_condition == "NO_PROSECUTION_AGAINST_WILL":
        if victim_withdrew_intent is True:
            cond_ok = False
            cond_note = "Victim expressly withdrew intent to punish (반의사불벌죄)."
            constraints.append("Express withdrawal -> procedural bar (공소권없음).")
        elif victim_withdrew_intent is False:
            cond_ok = True
            cond_note = "No withdrawal of punishment intent on record."
        else:
            cond_ok = None
            cond_note = "Punishment intent status unverified."

    # 4. Concurrent vs. continuous offense aggregation guard (prevents illegal summation!)
    act_list = list(acts)
    agg_mode = "NONE"
    max_group = 0
    threshold_met: bool | None = None
    if act_list:
        by_group: dict[str, int] = {}
        for item in act_list:
            if item.amount_krw < 0:
                raise ValueError(f"Negative amount in act {item.act_id}")
            by_group[item.group_id] = by_group.get(item.group_id, 0) + item.amount_krw
        max_group = max(by_group.values())
        total_all = sum(by_group.values())
        agg_mode = "SINGLE_CONTINUOUS" if len(by_group) == 1 else "SEPARATE_CONCURRENT_GROUPS"
        if rule.aggravated_threshold_krw is not None:
            threshold_met = max_group >= rule.aggravated_threshold_krw
            if len(by_group) > 1 and total_all >= rule.aggravated_threshold_krw and not threshold_met:
                constraints.append(
                    f"AGGREGATION_GUARD: Combined total ({total_all:,} KRW) crosses "
                    f"{rule.aggravated_threshold_krw:,} KRW, but max single offense group is "
                    f"{max_group:,} KRW. Never sum independent concurrent offenses (실체적 경합) "
                    f"to trigger an aggravated economic-crime threshold."
                )

    return ProceduralGateResult(
        offense_code=rule.code,
        act_date=act_date.isoformat(),
        eval_date=eval_date.isoformat(),
        applicable_law_regime=regime,
        sol_basis=sol_basis,
        sol_years=sol_years,
        sol_expiry_date=expiry.isoformat(),
        sol_expired=sol_expired,
        applicable_condition=applicable_condition,
        condition_satisfied=cond_ok,
        condition_note=cond_note,
        aggregation_mode=agg_mode,
        max_single_group_krw=max_group,
        aggravated_threshold_met=threshold_met,
        hard_constraints=constraints,
    )
