"""Unit and end-to-end tests for legal-reasoning-pipeline (100% synthetic data)."""
from __future__ import annotations

import copy
from datetime import date
import json
from pathlib import Path
import unittest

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
from legal_reasoning_pipeline.validator import render_markdown_summary, validate_bundle

EXAMPLE_PATH = Path(__file__).resolve().parents[1] / "examples" / "synthetic_contract_vs_fraud.json"


class TestProceduralGate(unittest.TestCase):
    def test_tempus_regit_actum_condition_switch_and_leap_year_sol(self) -> None:
        rule = OffenseRule(
            code="DEMO_STALKING_LIKE",
            display_name="Demo Amended Offense",
            statute_ref="Demo Act Art. 18",
            penalty_tier="IMPRISONMENT_LT_5Y_OR_FINE",
            prosecution_condition="NONE",
            amendment_effective_date="2023-07-11",
            prior_law_condition="NO_PROSECUTION_AGAINST_WILL",
        )
        # Act before cutoff inherits prior anti-intent condition; leap-day safely clamps to Feb 28.
        pre = evaluate_procedural_gate(
            rule,
            act_date=date(2020, 2, 29),
            eval_date=date(2024, 1, 10),
            victim_withdrew_intent=True,
        )
        self.assertEqual(pre.applicable_law_regime, "PRIOR_LAW")
        self.assertEqual(pre.sol_expiry_date, "2025-02-28")
        self.assertFalse(pre.sol_expired)
        self.assertEqual(pre.applicable_condition, "NO_PROSECUTION_AGAINST_WILL")
        self.assertFalse(pre.condition_satisfied)

        # Act on/after cutoff uses amended regime where withdrawal does not bar prosecution.
        post = evaluate_procedural_gate(
            rule,
            act_date=date(2023, 8, 1),
            eval_date=date(2026, 1, 1),
            victim_withdrew_intent=True,
        )
        self.assertEqual(post.applicable_law_regime, "CURRENT_LAW")
        self.assertTrue(post.condition_satisfied)

    def test_blocks_summing_independent_concurrent_groups(self) -> None:
        rule = OffenseRule(
            code="ECON_DEMO",
            display_name="Economic Offense Demo",
            statute_ref="Demo Art. 3",
            penalty_tier="IMPRISONMENT_GE_10Y",
            aggravated_threshold_krw=500_000_000,
        )
        # Two separate groups: 300M + 250M = 550M combined, but neither single group hits 500M!
        res = evaluate_procedural_gate(
            rule,
            act_date=date(2024, 5, 1),
            eval_date=date(2026, 1, 1),
            acts=[
                ActAmount("A1", 300_000_000, "VICTIM_1"),
                ActAmount("A2", 250_000_000, "VICTIM_2"),
            ],
        )
        self.assertEqual(res.aggregation_mode, "SEPARATE_CONCURRENT_GROUPS")
        self.assertEqual(res.max_single_group_krw, 300_000_000)
        self.assertFalse(res.aggravated_threshold_met)
        self.assertTrue(any("AGGREGATION_GUARD" in c for c in res.hard_constraints))


class TestPrecedentScoring(unittest.TestCase):
    def test_rejects_missing_defense_query_weak_fit_primary_and_one_sided_list(self) -> None:
        weak = PrecedentEvaluation(
            precedent_id="SYN-2022-0001",
            court="Demo Court",
            date="2022-01-01",
            direction="CONVICTION",
            role_label="PRO_CONVICTION",
            axis_scores={
                "statute_match": 15,
                "actor_status": 10,
                "act_structure": 10,
                "object_amount_time": 5,
                "court_role": 10,
            },  # 50/100 < 65
            core_doctrine="Generic doctrine.",
            distinguishing="",
            db_verified_3elem=False,
            is_primary_citation=True,
        )
        res = audit_stage2_charge(
            "Fraud Demo",
            queries={
                "element_doctrine": "What constitutes criminal deception at contracting?",
                "fact_pattern": "Advance wire prior to delayed delivery.",
                "defense_win_query": "",
                "procedural_query": "Single continuous offense vs concurrent offenses.",
            },
            precedents=[weak],
        )
        self.assertFalse(res.passed)
        joined = "\n".join(res.errors)
        self.assertIn("MISSING_QUERY_BRANCH", joined)
        self.assertIn("UNVERIFIED_PRECEDENT", joined)
        self.assertIn("MISSING_DISTINGUISHING", joined)
        self.assertIn("WEAK_FIT_PRIMARY", joined)
        self.assertIn("MISSING_CONTRASTIVE_PAIR", joined)


class TestElementGate(unittest.TestCase):
    def test_rejects_element_transfer_person_score_hedged_label_and_axis_mismatch(self) -> None:
        bad_unit = Stage3UnitEvaluation(
            unit_id="U1",
            charge_name="Demo Breach",
            mens_rea_anchor="",
            non_transfer_declaration="",
            elements=[
                ElementRow("Policy omission", "OBJECTIVE", "MET", ("No signoff",), ("Urgent order",)),
                ElementRow(
                    "Intent to cause loss",
                    "SUBJECTIVE",
                    "MET",
                    ("Inferred from policy omission",),
                    (),
                    inferred_from_elements=("Policy omission",),
                ),
            ],
            statements=[
                StatementCredibility(
                    speaker_id="S1",
                    statement_id="ST1",
                    slots={"consistency": "ok"},
                    holistic_person_score=0.82,
                )
            ],
            bottlenecks=[],
            disposition_axis="INSUFFICIENT_EVIDENCE / REFER_PROSECUTION",
        )
        rep = audit_stage3_unit(bad_unit)
        self.assertFalse(rep.passed)
        joined = "\n".join(rep.errors)
        self.assertIn("MISSING_TEMPORAL_ANCHOR", joined)
        self.assertIn("MISSING_NON_TRANSFER_DECLARATION", joined)
        self.assertIn("ILLEGAL_ELEMENT_TRANSFER", joined)
        self.assertIn("HOLISTIC_PERSON_SCORE_BANNED", joined)
        self.assertIn("BLANK_CREDIBILITY_SLOT", joined)
        self.assertIn("INVALID_OR_HEDGED_DISPOSITION", joined)

    def test_distinguishes_no_crime_vs_insufficient_evidence(self) -> None:
        unit = Stage3UnitEvaluation(
            unit_id="U2",
            charge_name="Demo Theft",
            mens_rea_anchor="At taking time (2025-01-01).",
            non_transfer_declaration="Possession does not auto-prove unlawful intent.",
            elements=[
                ElementRow("Taking", "OBJECTIVE", "UNMET_EVIDENCE", ("Claim",), ("Denial",)),
                ElementRow("Intent", "SUBJECTIVE", "PENDING", (), ("Unverified",)),
            ],
            statements=[],
            bottlenecks=[
                BottleneckBranch("Taking", "CCTV", "Verify removal", "REFER_PROSECUTION", "INSUFFICIENT_EVIDENCE")
            ],
            disposition_axis="NO_CRIME_ESTABLISHED",
        )
        rep = audit_stage3_unit(unit)
        self.assertFalse(rep.passed)
        self.assertTrue(any("DISPOSITION_AXIS_MISMATCH" in e for e in rep.errors))


class TestEndToEndBundle(unittest.TestCase):
    def test_synthetic_example_passes_and_renders_markdown(self) -> None:
        bundle = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))
        rep = validate_bundle(bundle)
        self.assertTrue(rep["passed"], rep)
        md = render_markdown_summary(bundle, rep)
        self.assertIn("8-Column Precedent Matrix", md)
        self.assertIn("SYN-2024-0011", md)
        self.assertIn("SYN-2023-0088", md)
        self.assertIn("**Decisive variable**:", md)

    def test_catches_stage1_verdict_leak_and_missing_ancillary_charge(self) -> None:
        bundle = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))
        mutated = copy.deepcopy(bundle)
        mutated["stage1"]["acts"][0]["summary"] += " -> 송치 의견"
        mutated["declared_charges"].append("Ancillary Forgery Demo")
        rep = validate_bundle(mutated)
        self.assertFalse(rep["passed"])
        self.assertTrue(any("STAGE1_PREMATURE_LEGAL_VERDICT" in e for e in rep["stage1_errors"]))
        self.assertTrue(any("EQUAL_DENSITY_VIOLATION" in e for e in rep["equal_density_errors"]))


if __name__ == "__main__":
    unittest.main()
