# -*- coding: utf-8 -*-
"""Offline persona evaluation harness.

This is intentionally deterministic: it validates that persona prompts include the
right memory/context and that recorded cases have explicit scoring expectations.
It can be extended to call the live LLM, but CI should not depend on paid APIs.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.services.persona import build_system_prompt


def main() -> int:
    root = ROOT
    chars = {c["character_id"]: c for c in json.loads((root / "data" / "characters.json").read_text(encoding="utf-8"))}
    cases = json.loads((root / "data" / "evals" / "persona_score_set.json").read_text(encoding="utf-8"))
    results = []
    failures = 0
    for case in cases:
        char = chars.get(case["character_id"])
        if not char:
            failures += 1
            results.append({"id": case["id"], "status": "fail", "reason": "missing character"})
            continue
        prompt = build_system_prompt(char, case.get("memory", ""))
        checks = {
            "has_output_contract": "Output Contract" in prompt,
            "has_character_name": char.get("name", "") in prompt,
            "has_memory_when_expected": bool(case.get("memory")) == ("Retrieved User Memories" in prompt),
            "has_scoring_contract": isinstance(case.get("must_include"), list) and isinstance(case.get("must_not_include"), list),
        }
        ok = all(checks.values())
        failures += 0 if ok else 1
        results.append({"id": case["id"], "status": "pass" if ok else "fail", "checks": checks})
    out = root / "data" / "evals" / "persona_eval_report.json"
    out.write_text(json.dumps({"total": len(cases), "failures": failures, "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"total": len(cases), "failures": failures}, ensure_ascii=False))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
