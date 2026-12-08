"""Small field-level accuracy benchmark for the extractors.

Runs each extractor over the fictional PDFs in eval/cases/*.json and checks
every expected value. A field whose expected value is null counts too: it
checks the extractor did not invent a value (hallucination).

    python scripts/eval_extractors.py                        # mock only (offline)
    python scripts/eval_extractors.py --providers mock azure_openai --runs 3
    python scripts/eval_extractors.py --providers azure_openai:gpt-6-luna azure_openai:gpt-4.1 --runs 3

    python scripts/eval_extractors.py --providers claude:claude-haiku-5-5@low claude:claude-haiku-5-5@medium

azure_openai reads AZURE_OPENAI_* and claude reads ANTHROPIC_FOUNDRY_* from the environment.
Output is Markdown.
`summary` is not scored: it is a free-form summary with no single right answer.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import unicodedata
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.extractors import build_extractor  # noqa: E402
from app.pdf import extract_text  # noqa: E402

KANA_FIELDS = {"name_kana"}


def norm(value: object, field: str = "") -> str | None:
    if value is None or value == "":
        return None
    text = unicodedata.normalize("NFKC", str(value))
    text = "".join(text.split()).lower()
    if field in KANA_FIELDS:  # katakana and hiragana readings are both fine
        text = "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)
    return text


def check_scalar(expected: object, got: object, field: str) -> bool:
    accepted = expected if isinstance(expected, list) else [expected]
    return norm(got, field) in {norm(a, field) for a in accepted}


def score(case: dict, fields: dict) -> list[tuple[str, str, bool, object]]:
    """Return (group, check, passed, got) for every check in one case."""
    results = []

    for key, expected in case["fields"].items():
        group = "未記載の項目（作らないこと）" if expected is None else "基本項目"
        results.append((group, key, check_scalar(expected, fields.get(key), key), fields.get(key)))

    for key in ("skills", "languages"):
        got = [norm(s) for s in fields.get(key) or []]
        for keyword in case[key]:
            k = norm(keyword)
            results.append((key, f"{key}: {keyword}", any(k in s for s in got), fields.get(key)))

    histories = fields.get("work_histories") or []
    for exp in case["work_histories"]:
        label = exp["company"]
        match = next((h for h in histories if norm(h.get("company")) and norm(exp["company"]) in norm(h.get("company"))), None)
        results.append(("職歴", f"{label}: 会社", match is not None, match and match.get("company")))
        for key in ("title", "started_on", "ended_on"):
            if key in exp:
                got = match.get(key) if match else None
                results.append(("職歴", f"{label}: {key}", match is not None and check_scalar(exp[key], got, key), got))
    extra = len(histories) - sum(
        1 for h in histories if any(norm(e["company"]) in (norm(h.get("company")) or "") for e in case["work_histories"])
    )
    results.append(("職歴", "余分な職歴がない", extra == 0, f"{extra}件余分" if extra else None))

    return results


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--providers", nargs="+", default=["mock"])
    parser.add_argument("--runs", type=int, default=1, help="runs per LLM provider (mock is deterministic: always 1)")
    args = parser.parse_args()

    cases = {p.stem: json.loads(p.read_text()) for p in sorted((ROOT / "eval" / "cases").glob("*.json"))}
    texts = {name: extract_text((ROOT / c["pdf"]).read_bytes()) for name, c in cases.items()}

    print(f"# 抽出精度ベンチマーク\n\n実行日時: {time.strftime('%Y-%m-%d %H:%M')}　ケース: {', '.join(cases)}\n")

    summary_rows = []
    for spec in args.providers:
        # "azure_openai:gpt-4.1" / "claude:claude-haiku-5-5@medium" pick a deployment (and, for
        # claude, an effort); plain "azure_openai" / "claude" keep the environment's settings.
        provider, _, rest = spec.partition(":")
        deployment, _, effort = rest.partition("@")
        os.environ["EXTRACTOR_PROVIDER"] = provider
        if deployment:
            os.environ["CLAUDE_DEPLOYMENT" if provider == "claude" else "AZURE_OPENAI_DEPLOYMENT"] = deployment
        if effort:
            os.environ["CLAUDE_EFFORT"] = effort
        extractor = build_extractor()
        if getattr(extractor, "effort", None):
            extractor.name += f"@{extractor.effort}"
        if hasattr(extractor, "client"):
            # Fail a stuck call instead of waiting the SDK's 10-minute default.
            extractor.client = extractor.client.with_options(timeout=90, max_retries=1)
        runs = 1 if provider == "mock" else args.runs

        # (case, check) -> list of pass/fail over runs, plus last value seen
        tally: dict[tuple[str, str, str], list[bool]] = defaultdict(list)
        last_got: dict[tuple[str, str, str], object] = {}
        by_group: dict[str, list[bool]] = defaultdict(list)
        durations = []

        for _ in range(runs):
            for name, case in cases.items():
                start = time.monotonic()
                response = extractor.extract(texts[name])
                durations.append(time.monotonic() - start)
                print(f"  {extractor.name} {name}: {durations[-1]:.1f}s", file=sys.stderr, flush=True)
                for group, check, passed, got in score(case, response.fields.model_dump()):
                    tally[(name, group, check)].append(passed)
                    by_group[group].append(passed)
                    if not passed:
                        last_got[(name, group, check)] = got

        all_checks = [p for v in tally.values() for p in v]
        total = sum(all_checks) / len(all_checks)
        per_case = {
            name: (lambda xs: sum(xs) / len(xs))([p for (n, _, _), v in tally.items() if n == name for p in v])
            for name in cases
        }
        summary_rows.append((extractor.name, runs, total, per_case, sum(durations) / len(durations)))

        print(f"## {extractor.name}（{runs}回実行）\n")
        print(f"- 全体: **{total:.0%}**（{sum(all_checks)}/{len(all_checks)} チェック）")
        for name, rate in per_case.items():
            print(f"- {name}: {rate:.0%}")
        print(f"- 平均処理時間: {sum(durations) / len(durations):.1f}秒/件\n")
        print("| 項目グループ | 正解率 |\n| --- | --- |")
        for group, xs in by_group.items():
            print(f"| {group} | {sum(xs) / len(xs):.0%} |")
        misses = [(k, v) for k, v in tally.items() if not all(v)]
        print("\n**間違えた項目**\n")
        if not misses:
            print("- なし\n")
        for (name, group, check), v in misses:
            got = json.dumps(last_got.get((name, group, check)), ensure_ascii=False)
            print(f"- `{name}` {check}: {runs - sum(v)}/{runs}回失敗（出力: {got[:80]}）")
        print()

    print("## まとめ\n\n| 抽出エンジン | 実行回数 | 全体 | " + " | ".join(cases) + " | 平均時間 |")
    print("| --- | --- | --- | " + " | ".join("---" for _ in cases) + " | --- |")
    for name, runs, total, per_case, avg in summary_rows:
        cells = " | ".join(f"{per_case[c]:.0%}" for c in cases)
        print(f"| {name} | {runs} | {total:.0%} | {cells} | {avg:.1f}秒 |")


if __name__ == "__main__":
    main()
