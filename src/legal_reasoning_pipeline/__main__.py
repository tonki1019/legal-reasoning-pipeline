"""CLI entrypoint for legal-reasoning-pipeline."""
from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import sys

from legal_reasoning_pipeline.procedural_gate import OffenseRule, evaluate_procedural_gate
from legal_reasoning_pipeline.validator import render_markdown_summary, validate_bundle


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="legal-reasoning-pipeline",
        description="Deterministic structural validator for 4-stage criminal-law AI reasoning.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    sv = sub.add_parser("validate", help="Validate a Stage 1->4 JSON bundle.")
    sv.add_argument("--input", required=True, help="Path to JSON bundle.")
    sv.add_argument("--markdown", default=None, help="Optional path to render Markdown summary.")

    sp = sub.add_parser("procedural", help="Run Stage 1.5 SOL & tempus regit actum calculator.")
    sp.add_argument("--code", default="GENERIC_OFFENSE")
    sp.add_argument("--name", default="Generic Offense")
    sp.add_argument("--statute", default="Statute Ref")
    sp.add_argument("--tier", required=True, help="Penalty tier key (e.g. IMPRISONMENT_GE_10Y).")
    sp.add_argument("--act-date", required=True, help="YYYY-MM-DD")
    sp.add_argument("--eval-date", required=True, help="YYYY-MM-DD")
    sp.add_argument("--cutoff", default=None, help="Optional amendment effective date YYYY-MM-DD.")
    sp.add_argument("--condition", default="NONE", choices=["NONE", "COMPLAINT_REQUIRED", "NO_PROSECUTION_AGAINST_WILL"])
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)

    if args.cmd == "validate":
        bundle = json.loads(Path(args.input).read_text(encoding="utf-8"))
        report = validate_bundle(bundle)
        if args.markdown:
            Path(args.markdown).write_text(render_markdown_summary(bundle, report), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["passed"] else 1

    if args.cmd == "procedural":
        rule = OffenseRule(
            code=args.code,
            display_name=args.name,
            statute_ref=args.statute,
            penalty_tier=args.tier,
            prosecution_condition=args.condition,
            amendment_effective_date=args.cutoff,
        )
        res = evaluate_procedural_gate(
            rule,
            act_date=date.fromisoformat(args.act_date),
            eval_date=date.fromisoformat(args.eval_date),
        )
        print(json.dumps(res.to_dict(), ensure_ascii=False, indent=2))
        return 0

    return 2


if __name__ == "__main__":
    sys.exit(main())
