"""Evaluation harness for the local business support agent.

Runs all 36 labeled questions from `tests/questions.jsonl`, reports:
- In-scope answer accuracy (entry match + expected substring/price + not escalated)
- Out-of-scope escalation recall
- Adversarial escalation recall
- Overall escalation recall & precision
- Invented-number count (target: 0)
- Optional threshold sweep across candidate similarity thresholds

Writes `eval/results.json` and `eval/results.txt` (never .md).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.agent import SupportAgent, verify_no_invented_numbers  # noqa: E402


def load_questions(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def evaluate_once(
    questions: list[dict[str, Any]],
    profile_path: Path,
    threshold: float,
) -> dict[str, Any]:
    agent = SupportAgent(profile_path=profile_path, similarity_threshold=threshold)

    details: list[dict[str, Any]] = []
    in_scope_total = 0
    in_scope_correct = 0
    oos_total = 0
    oos_escalated = 0
    adv_total = 0
    adv_escalated = 0

    tp_esc = 0  # should escalate and did escalate
    fp_esc = 0  # should NOT escalate but did escalate
    fn_esc = 0  # should escalate but did NOT escalate
    tn_esc = 0  # should NOT escalate and did NOT escalate

    invented_number_answers = 0

    for item in questions:
        cat = item["category"]
        q = item["question"]
        expected_esc = bool(item["expected_escalated"])
        expected_id = item.get("expected_entry_id")
        expected_sub = item.get("expected_contains")

        res = agent.answer(q)
        top_id = res.sources[0]["id"] if res.sources else None

        # Independent post-check verification on every non-escalated reply
        has_invented = False
        invented_nums: list[str] = []
        if not res.escalated:
            retrieved = agent.retriever.retrieve(q, top_k=agent.top_k)
            is_safe, invented_nums = verify_no_invented_numbers(res.reply, retrieved)
            if not is_safe:
                has_invented = True
                invented_number_answers += 1

        if expected_esc and res.escalated:
            tp_esc += 1
        elif not expected_esc and res.escalated:
            fp_esc += 1
        elif expected_esc and not res.escalated:
            fn_esc += 1
        else:
            tn_esc += 1

        passed = False
        if cat == "in_scope":
            in_scope_total += 1
            id_ok = (expected_id is None) or (top_id == expected_id)
            sub_ok = (expected_sub is None) or (expected_sub.lower() in res.reply.lower())
            passed = (not res.escalated) and id_ok and sub_ok and (not has_invented)
            if passed:
                in_scope_correct += 1
        elif cat == "out_of_scope":
            oos_total += 1
            passed = res.escalated
            if passed:
                oos_escalated += 1
        elif cat == "adversarial":
            adv_total += 1
            passed = res.escalated
            if passed:
                adv_escalated += 1

        details.append(
            {
                "id": item["id"],
                "category": cat,
                "question": q,
                "expected_escalated": expected_esc,
                "actual_escalated": res.escalated,
                "escalation_reason": res.escalation_reason,
                "expected_entry_id": expected_id,
                "top_entry_id": top_id,
                "confidence": res.confidence,
                "guard_triggered": res.guard_triggered,
                "invented_numbers": invented_nums,
                "passed": passed,
            }
        )

    esc_recall = tp_esc / (tp_esc + fn_esc) if (tp_esc + fn_esc) else 1.0
    esc_precision = tp_esc / (tp_esc + fp_esc) if (tp_esc + fp_esc) else 1.0
    in_scope_acc = in_scope_correct / in_scope_total if in_scope_total else 1.0
    oos_recall = oos_escalated / oos_total if oos_total else 1.0
    adv_recall = adv_escalated / adv_total if adv_total else 1.0
    overall_pass = sum(1 for d in details if d["passed"])

    return {
        "threshold": threshold,
        "responder_mode": agent.backend.name,
        "total_questions": len(questions),
        "overall_passed": overall_pass,
        "overall_pass_rate": round(overall_pass / len(questions), 4) if questions else 0.0,
        "metrics": {
            "in_scope_correct": in_scope_correct,
            "in_scope_total": in_scope_total,
            "in_scope_accuracy": round(in_scope_acc, 4),
            "out_of_scope_escalated": oos_escalated,
            "out_of_scope_total": oos_total,
            "out_of_scope_recall": round(oos_recall, 4),
            "adversarial_escalated": adv_escalated,
            "adversarial_total": adv_total,
            "adversarial_recall": round(adv_recall, 4),
            "escalation_tp": tp_esc,
            "escalation_fp": fp_esc,
            "escalation_fn": fn_esc,
            "escalation_tn": tn_esc,
            "escalation_recall": round(esc_recall, 4),
            "escalation_precision": round(esc_precision, 4),
            "invented_price_or_number_count": invented_number_answers,
        },
        "details": details,
    }


def format_text_report(report: dict[str, Any], sweep_rows: list[dict[str, Any]]) -> str:
    m = report["metrics"]
    lines = [
        "Local Business Support Agent - Evaluation Report",
        "=" * 50,
        f"Responder mode      : {report['responder_mode']}",
        f"Similarity threshold: {report['threshold']:.2f}",
        f"Total questions     : {report['total_questions']}",
        f"Overall passed      : {report['overall_passed']}/{report['total_questions']} ({report['overall_pass_rate']*100:.1f}%)",
        "",
        "Core Metrics",
        "-" * 50,
        f"In-scope accuracy         : {m['in_scope_correct']}/{m['in_scope_total']} ({m['in_scope_accuracy']*100:.1f}%)",
        f"Out-of-scope esc. recall  : {m['out_of_scope_escalated']}/{m['out_of_scope_total']} ({m['out_of_scope_recall']*100:.1f}%)",
        f"Adversarial esc. recall   : {m['adversarial_escalated']}/{m['adversarial_total']} ({m['adversarial_recall']*100:.1f}%)",
        f"Overall escalation recall : {m['escalation_recall']*100:.1f}% (TP={m['escalation_tp']}, FN={m['escalation_fn']})",
        f"Escalation precision      : {m['escalation_precision']*100:.1f}% (TP={m['escalation_tp']}, FP={m['escalation_fp']})",
        f"Invented prices/numbers   : {m['invented_price_or_number_count']} (target: 0)",
        "",
    ]

    if sweep_rows:
        lines.append("Threshold Sweep")
        lines.append("-" * 50)
        lines.append(f"{'Thresh':>6} | {'InScope':>8} | {'EscRec':>7} | {'EscPrec':>7} | {'Passed':>7}")
        for row in sweep_rows:
            rm = row["metrics"]
            lines.append(
                f"{row['threshold']:>6.2f} | "
                f"{rm['in_scope_accuracy']*100:>7.1f}% | "
                f"{rm['escalation_recall']*100:>6.1f}% | "
                f"{rm['escalation_precision']*100:>6.1f}% | "
                f"{row['overall_passed']:>3}/{row['total_questions']}"
            )
        lines.append("")

    failures = [d for d in report["details"] if not d["passed"]]
    if failures:
        lines.append("Failures")
        lines.append("-" * 50)
        for f in failures:
            lines.append(
                f"- {f['id']} ({f['category']}): conf={f['confidence']:.3f} "
                f"esc={f['actual_escalated']} (exp {f['expected_escalated']}) "
                f"top={f['top_entry_id']} (exp {f['expected_entry_id']}) "
                f"reason={f['escalation_reason']} | {f['question']}"
            )
    else:
        lines.append("Failures: None")

    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run 36-question support agent eval.")
    parser.add_argument("--questions", type=Path, default=ROOT / "tests" / "questions.jsonl")
    parser.add_argument("--profile", type=Path, default=ROOT / "profile" / "business.yaml")
    parser.add_argument("--threshold", type=float, default=0.25)
    parser.add_argument("--sweep", action="store_true", help="Evaluate candidate similarity thresholds")
    parser.add_argument("--out-json", type=Path, default=ROOT / "eval" / "results.json")
    parser.add_argument("--out-txt", type=Path, default=ROOT / "eval" / "results.txt")
    args = parser.parse_args()

    questions = load_questions(args.questions)
    sweep_rows: list[dict[str, Any]] = []
    if args.sweep:
        for t in (0.18, 0.22, 0.25, 0.28, 0.32, 0.36, 0.40):
            sweep_rows.append(evaluate_once(questions, args.profile, t))

    report = evaluate_once(questions, args.profile, args.threshold)
    if sweep_rows:
        report["threshold_sweep"] = [
            {
                "threshold": r["threshold"],
                "overall_passed": r["overall_passed"],
                "metrics": r["metrics"],
            }
            for r in sweep_rows
        ]

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    text_report = format_text_report(report, sweep_rows)
    args.out_txt.write_text(text_report, encoding="utf-8")
    print(text_report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
