"""Evaluation harness for SafeReport AI providers against eval_dataset.json.

Usage (from backend/):
  python -m scripts.evaluate --provider mock
  python -m scripts.evaluate --provider jev
  python -m scripts.evaluate --provider llm

Never logs victim/synthetic descriptions to the app logger (plain print only).
"""
import argparse
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.ai.validator import validate_ai_output
from app.risk_engine import TECH_LABELS, calculate_risk

INDICATORS = ("death_threat", "weapon", "immediate", "recurring", "stalking", "tech")
LEVELS = ("LOW", "MEDIUM", "HIGH")


def _get_provider(name: str):
    if name == "jev":
        from app.ai.jev_provider import JevProvider

        return JevProvider()
    if name == "llm":
        from app.ai.llm_provider import LLMProvider

        return LLMProvider()
    from app.ai.mock_provider import MockProvider

    return MockProvider()


def _extract_indicators(ai) -> dict[str, bool]:
    indicators_lower = [k.lower() for k in ai.key_indicators]
    death_threat = bool(
        ai.threat_detected
        and any(kw in " ".join(indicators_lower) for kw in ("death threat", "kill", "threat"))
    )
    tech = any(a.lower() in TECH_LABELS for a in ai.abuse_types) or any(
        "monitor" in k or "phone" in k for k in indicators_lower
    )
    return {
        "death_threat": death_threat,
        "weapon": bool(ai.weapon_mentioned),
        "immediate": bool(ai.immediate_danger),
        "recurring": bool(ai.recurring_incident),
        "stalking": bool(ai.stalking_detected),
        "tech": tech,
    }


def _safe_div(num: float, den: float) -> float:
    return num / den if den > 0 else 0.0


def _prf(tp: int, fp: int, fn: int) -> dict[str, float]:
    p = _safe_div(tp, tp + fp)
    r = _safe_div(tp, tp + fn)
    f1 = _safe_div(2 * p * r, p + r)
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f1, 4), "tp": tp, "fp": fp, "fn": fn}


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate SafeReport AI provider")
    parser.add_argument("--provider", choices=("mock", "jev", "llm"), default="mock")
    parser.add_argument(
        "--dataset",
        default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "eval_dataset.json"),
    )
    args = parser.parse_args()

    with open(args.dataset, encoding="utf-8") as f:
        cases = json.load(f)

    provider = _get_provider(args.provider)
    ind_counts = {k: {"tp": 0, "fp": 0, "fn": 0} for k in INDICATORS}
    confusion = {exp: {pred: 0 for pred in LEVELS} for exp in LEVELS}
    by_lang: dict[str, dict[str, int]] = defaultdict(lambda: {"correct": 0, "total": 0})
    by_cat: dict[str, dict[str, int]] = defaultdict(lambda: {"correct": 0, "total": 0})
    misclassified: list[dict] = []
    errors: list[dict] = []
    correct = 0
    evaluated = 0
    high_total = 0
    high_tp = 0

    for c in cases:
        cid = c["id"]
        lang = c["lang"]
        cat = c["category"]
        exp_lvl = c["expected_level"]
        exp_score = c["expected_score"]
        exp_ind = c["expected_indicators"]

        try:
            raw_ai = provider.analyze(c["description"])
            ai = validate_ai_output(raw_ai.model_dump() if hasattr(raw_ai, "model_dump") else raw_ai)
            score, lvl, _reasons = calculate_risk(ai)
        except Exception as exc:
            errors.append({"id": cid, "lang": lang, "category": cat, "error": str(exc)})
            continue

        evaluated += 1
        pred_ind = _extract_indicators(ai)
        for k in INDICATORS:
            p_val = bool(pred_ind[k])
            e_val = bool(exp_ind[k])
            if p_val and e_val:
                ind_counts[k]["tp"] += 1
            elif p_val and not e_val:
                ind_counts[k]["fp"] += 1
            elif not p_val and e_val:
                ind_counts[k]["fn"] += 1

        if exp_lvl in confusion and lvl in confusion[exp_lvl]:
            confusion[exp_lvl][lvl] += 1

        is_ok = lvl == exp_lvl
        if is_ok:
            correct += 1
        else:
            misclassified.append({
                "id": cid,
                "lang": lang,
                "category": cat,
                "expected_level": exp_lvl,
                "expected_score": exp_score,
                "predicted_level": lvl,
                "predicted_score": score,
            })

        if exp_lvl == "HIGH":
            high_total += 1
            if lvl == "HIGH":
                high_tp += 1

        by_lang[lang]["total"] += 1
        by_lang[lang]["correct"] += int(is_ok)
        by_cat[cat]["total"] += 1
        by_cat[cat]["correct"] += int(is_ok)

    ind_metrics = {k: _prf(v["tp"], v["fp"], v["fn"]) for k, v in ind_counts.items()}
    overall_acc = round(_safe_div(correct, evaluated), 4)
    high_recall = round(_safe_div(high_tp, high_total), 4)

    lang_summary = {
        k: {"correct": v["correct"], "total": v["total"], "accuracy": round(_safe_div(v["correct"], v["total"]), 4)}
        for k, v in sorted(by_lang.items())
    }
    cat_summary = {
        k: {"correct": v["correct"], "total": v["total"], "accuracy": round(_safe_div(v["correct"], v["total"]), 4)}
        for k, v in sorted(by_cat.items())
    }

    results = {
        "provider": args.provider,
        "total_cases": len(cases),
        "evaluated": evaluated,
        "error_count": len(errors),
        "errors": errors,
        "overall_level_accuracy": overall_acc,
        "high_recall": high_recall,
        "high_tp": high_tp,
        "high_total": high_total,
        "indicator_metrics": ind_metrics,
        "confusion_matrix": confusion,
        "by_language": lang_summary,
        "by_category": cat_summary,
        "misclassified": misclassified,
    }

    out_dir = os.path.dirname(os.path.abspath(__file__))
    json_path = os.path.join(out_dir, f"eval_results_{args.provider}.json")
    md_path = os.path.join(out_dir, f"eval_results_{args.provider}.md")

    with open(json_path, "w", encoding="utf-8") as jf:
        json.dump(results, jf, indent=2)

    md_lines = [
        f"| Metric | Value |",
        f"|---|---|",
        f"| Provider | `{args.provider}` |",
        f"| Evaluated / Total | {evaluated} / {len(cases)} (errors: {len(errors)}) |",
        f"| Overall Level Accuracy | {correct}/{evaluated} ({overall_acc * 100:.1f}%) |",
        f"| HIGH Recall | {high_tp}/{high_total} ({high_recall * 100:.1f}%) |",
        "",
        "| Indicator | Precision | Recall | F1 | TP | FP | FN |",
        "|---|---|---|---|---|---|---|",
    ]
    for k in INDICATORS:
        m = ind_metrics[k]
        md_lines.append(
            f"| {k} | {m['precision']:.3f} | {m['recall']:.3f} | {m['f1']:.3f} | {m['tp']} | {m['fp']} | {m['fn']} |"
        )
    md_lines.extend([
        "",
        "| Expected \\ Predicted | LOW | MEDIUM | HIGH |",
        "|---|---|---|---|",
    ])
    for exp in LEVELS:
        row = confusion[exp]
        md_lines.append(f"| {exp} | {row['LOW']} | {row['MEDIUM']} | {row['HIGH']} |")
    md_lines.extend([
        "",
        "| Language | Correct | Total | Accuracy |",
        "|---|---|---|---|",
    ])
    for k, v in lang_summary.items():
        md_lines.append(f"| {k} | {v['correct']} | {v['total']} | {v['accuracy'] * 100:.1f}% |")
    md_lines.extend([
        "",
        "| Category | Correct | Total | Accuracy |",
        "|---|---|---|---|",
    ])
    for k, v in cat_summary.items():
        md_lines.append(f"| {k} | {v['correct']} | {v['total']} | {v['accuracy'] * 100:.1f}% |")
    md_lines.extend([
        "",
        "| Case ID | Lang | Category | Expected | Predicted |",
        "|---|---|---|---|---|",
    ])
    for m in misclassified:
        md_lines.append(
            f"| {m['id']} | {m['lang']} | {m['category']} | {m['expected_level']} ({m['expected_score']}) | {m['predicted_level']} ({m['predicted_score']}) |"
        )

    with open(md_path, "w", encoding="utf-8") as mf:
        mf.write("\n".join(md_lines) + "\n")

    print(f"=== SafeReport Evaluation ({args.provider}) ===")
    print(f"Evaluated: {evaluated}/{len(cases)} | Errors: {len(errors)}")
    print(f"Overall Level Accuracy: {correct}/{evaluated} ({overall_acc * 100:.1f}%)")
    print(f"HIGH Recall:            {high_tp}/{high_total} ({high_recall * 100:.1f}%)")
    print("\nPer-Indicator Metrics:")
    print(f"{'Indicator':<14} {'Prec':>7} {'Recall':>7} {'F1':>7} {'TP':>4} {'FP':>4} {'FN':>4}")
    for k in INDICATORS:
        m = ind_metrics[k]
        print(f"{k:<14} {m['precision']:>7.3f} {m['recall']:>7.3f} {m['f1']:>7.3f} {m['tp']:>4} {m['fp']:>4} {m['fn']:>4}")
    print("\nConfusion Matrix (rows=Expected, cols=Predicted):")
    print(f"{'':<10} {'LOW':>7} {'MEDIUM':>7} {'HIGH':>7}")
    for exp in LEVELS:
        row = confusion[exp]
        print(f"{exp:<10} {row['LOW']:>7} {row['MEDIUM']:>7} {row['HIGH']:>7}")
    print("\nBy Language:")
    for k, v in lang_summary.items():
        print(f"  {k}: {v['correct']}/{v['total']} ({v['accuracy'] * 100:.1f}%)")
    print("\nBy Category:")
    for k, v in cat_summary.items():
        print(f"  {k}: {v['correct']}/{v['total']} ({v['accuracy'] * 100:.1f}%)")
    print(f"\nMisclassified ({len(misclassified)}):")
    for m in misclassified:
        print(
            f"  {m['id']} [{m['lang']}/{m['category']}]: "
            f"expected {m['expected_level']}({m['expected_score']}) -> "
            f"predicted {m['predicted_level']}({m['predicted_score']})"
        )
    if errors:
        print(f"\nErrors ({len(errors)}):")
        for e in errors:
            print(f"  {e['id']}: {e['error']}")
    print(f"\nSaved: {json_path}")
    print(f"Saved: {md_path}")


if __name__ == "__main__":
    main()
