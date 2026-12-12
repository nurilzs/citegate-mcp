"""Run the CiteGate benchmark against live Crossref and OpenAlex.

Benchmark is an evaluation harness, not an MCP tool.  It feeds references with
known expected statuses into the verifier and reports exact-status accuracy,
false positives, false negatives, and every failure.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from citegate.core import CitationVerifier  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", default=str(ROOT / "benchmark" / "cases.json"))
    parser.add_argument("--out", default=str(ROOT / "benchmark" / "report.json"))
    parser.add_argument("--markdown", default=str(ROOT / "benchmark" / "report.md"))
    args = parser.parse_args()

    cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    verifier = CitationVerifier()
    rows = []
    started = int(time.time())
    for case in cases:
        result = verifier.verify_reference(case["reference"])
        rows.append(
            {
                "id": case["id"],
                "category": case["category"],
                "expected": case["expected"],
                "actual": result["status"],
                "correct": result["status"] == case["expected"],
                "score": result.get("score"),
                "recommended_action": result.get("recommended_action"),
                "explanation": result.get("explanation"),
                "evidence_title": (result.get("evidence") or {}).get("title"),
                "evidence_doi": (result.get("evidence") or {}).get("doi"),
                "sources_checked": result.get("sources_checked"),
                "source_errors": result.get("source_errors"),
            }
        )
        print(f"{case['id']}: expected={case['expected']} actual={result['status']}")

    total = len(rows)
    correct = sum(1 for row in rows if row["correct"])
    fabricated = [row for row in rows if row["category"] == "fabricated"]
    verified_expected = [row for row in rows if row["expected"] == "verified"]
    report = {
        "generated_at": started,
        "total": total,
        "correct": correct,
        "exact_status_accuracy": round(correct / total, 4) if total else 0,
        "fabricated_total": len(fabricated),
        "fabricated_passed_as_verified": sum(
            1 for row in fabricated if row["actual"] == "verified"
        ),
        "real_verified_total": len(verified_expected),
        "real_verified_rejected": sum(
            1 for row in verified_expected if row["actual"] != "verified"
        ),
        "false_negative_definition": "A fabricated or mismatched reference passed as verified.",
        "false_positive_definition": "A real verified reference rejected or marked unresolved.",
        "rows": rows,
        "failures": [row for row in rows if not row["correct"]],
        "limitations": [
            "This is a small hackathon benchmark, not a field-wide accuracy claim.",
            "Live Crossref and OpenAlex metadata can change.",
            "not_found means no sufficiently similar indexed record was found, not proof of fabrication.",
        ],
    }
    Path(args.out).write_text(json.dumps(report, indent=2), encoding="utf-8")
    lines = [
        "# CiteGate benchmark report",
        "",
        f"- Cases: {total}",
        f"- Exact-status accuracy: {correct}/{total} ({report['exact_status_accuracy']:.1%})",
        f"- Fabricated references passed as verified: {report['fabricated_passed_as_verified']}/{len(fabricated)}",
        f"- Real verified references rejected: {report['real_verified_rejected']}/{len(verified_expected)}",
        "",
        "| Case | Category | Expected | Actual | Score |",
        "|---|---|---|---|---:|",
    ]
    for row in rows:
        lines.append(
            f"| {row['id']} | {row['category']} | {row['expected']} | {row['actual']} | {row['score']} |"
        )
    lines.extend(
        [
            "",
            "## Limitations",
            "",
            *[f"- {item}" for item in report["limitations"]],
            "",
        ]
    )
    Path(args.markdown).write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({k: report[k] for k in report if k not in {"rows", "failures"}}, indent=2))


if __name__ == "__main__":
    main()
