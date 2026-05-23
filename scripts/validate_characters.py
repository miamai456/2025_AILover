# -*- coding: utf-8 -*-
"""Validate data/characters.json and emit a machine-readable quality report."""
import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

REQUIRED_FIELDS = {
    "character_id": str,
    "name": str,
    "rarity": int,
    "region": str,
    "element": str,
    "weapon": str,
    "body_type": str,
    "searchable_text": str,
}

OPTIONAL_STRUCTURES = {
    "stats": dict,
    "stories": dict,
    "portraits": dict,
    "birthday_greetings": list,
    "festival_greetings": list,
    "nicknames": list,
}

ALLOWED_RARITY = {4, 5}
ALLOWED_REGIONS = {"\u8499\u5fb7", "\u7483\u6708", "\u7a3b\u59bb", "\u987b\u5f25", "\u67ab\u4e39", "\u7eb3\u5854", "\u81f3\u51ac", "\u574e\u745e\u4e9a", "\u5176\u4ed6"}
ALLOWED_ELEMENTS = {"\u706b", "\u6c34", "\u98ce", "\u96f7", "\u8349", "\u5ca9", "\u51b0", "\u65e0", ""}


def _issue(severity: str, character_id: str, field: str, message: str) -> dict[str, str]:
    return {"severity": severity, "character_id": character_id, "field": field, "message": message}


def validate_character(char: dict[str, Any], index: int) -> list[dict[str, str]]:
    cid = str(char.get("character_id") or f"<index:{index}>")
    issues: list[dict[str, str]] = []
    for field, expected in REQUIRED_FIELDS.items():
        value = char.get(field)
        if value is None or value == "":
            issues.append(_issue("error", cid, field, "required field is empty"))
            continue
        if not isinstance(value, expected):
            issues.append(_issue("error", cid, field, f"expected {expected.__name__}, got {type(value).__name__}"))
    for field, expected in OPTIONAL_STRUCTURES.items():
        value = char.get(field)
        if value is not None and not isinstance(value, expected):
            issues.append(_issue("warning", cid, field, f"expected {expected.__name__}, got {type(value).__name__}"))
    rarity = char.get("rarity")
    if isinstance(rarity, int) and rarity not in ALLOWED_RARITY:
        issues.append(_issue("warning", cid, "rarity", "rarity should be 4 or 5"))
    region = char.get("region")
    if isinstance(region, str) and region not in ALLOWED_REGIONS:
        issues.append(_issue("warning", cid, "region", "unknown region"))
    element = char.get("element")
    if isinstance(element, str) and element not in ALLOWED_ELEMENTS:
        issues.append(_issue("warning", cid, "element", "unknown element"))
    searchable = char.get("searchable_text")
    if isinstance(searchable, str) and len(searchable) < 20:
        issues.append(_issue("warning", cid, "searchable_text", "search index text is too short"))
    portraits = char.get("portraits") or {}
    if isinstance(portraits, dict) and not (portraits.get("\u7acb\u7ed8") or portraits.get("\u7acb\u7ed82") or char.get("image_url")):
        issues.append(_issue("warning", cid, "portraits", "no primary portrait or image_url"))
    return issues


def build_report(chars: list[dict[str, Any]]) -> dict[str, Any]:
    issues: list[dict[str, str]] = []
    ids = [str(c.get("character_id") or "") for c in chars]
    id_counts = Counter(ids)
    for cid, count in id_counts.items():
        if cid and count > 1:
            issues.append(_issue("error", cid, "character_id", f"duplicate id appears {count} times"))
    for index, char in enumerate(chars):
        if not isinstance(char, dict):
            issues.append(_issue("error", f"<index:{index}>", "$", "character item is not an object"))
            continue
        issues.extend(validate_character(char, index))
    by_severity = Counter(issue["severity"] for issue in issues)
    coverage = {
        field: round(sum(1 for c in chars if isinstance(c, dict) and c.get(field) not in (None, "")) / max(len(chars), 1), 4)
        for field in REQUIRED_FIELDS
    }
    distributions = {
        "region": Counter(str(c.get("region") or "") for c in chars if isinstance(c, dict)),
        "element": Counter(str(c.get("element") or "") for c in chars if isinstance(c, dict)),
        "rarity": Counter(str(c.get("rarity") or "") for c in chars if isinstance(c, dict)),
    }
    return {
        "total": len(chars),
        "issue_counts": dict(by_severity),
        "coverage": coverage,
        "distributions": {key: dict(value) for key, value in distributions.items()},
        "issues": issues,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--strict", action="store_true", help="exit non-zero when errors are present")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    path = root / "data" / "characters.json"
    if not path.exists():
        print(f"missing {path}")
        return 2
    chars = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(chars, list):
        print("characters.json root must be a list")
        return 2
    report = build_report(chars)
    out_json = root / "data" / "validate_characters_report.json"
    out_txt = root / "data" / "validate_characters_report.txt"
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        f"total: {report['total']}",
        f"errors: {report['issue_counts'].get('error', 0)}",
        f"warnings: {report['issue_counts'].get('warning', 0)}",
        "coverage:",
    ]
    lines.extend(f"  {field}: {ratio:.1%}" for field, ratio in sorted(report["coverage"].items()))
    if report["issues"]:
        lines.append("issues:")
        for issue in report["issues"][:80]:
            lines.append(f"  [{issue['severity']}] {issue['character_id']} {issue['field']}: {issue['message']}")
        if len(report["issues"]) > 80:
            lines.append(f"  ... {len(report['issues']) - 80} more")
    out_txt.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"wrote {out_json}")
    return 1 if args.strict and report["issue_counts"].get("error", 0) else 0


if __name__ == "__main__":
    raise SystemExit(main())
