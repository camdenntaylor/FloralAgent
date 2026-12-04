"""Evaluate portfolio retrieval quality against metadata-based ground truth.

Usage (needs local Supabase running, an ingested portfolio and GEMINI_API_KEY):
    uv run --project backend python scripts/eval_retrieval.py
    uv run --project backend python scripts/eval_retrieval.py --no-report   # terminal only

Each query in data/eval/retrieval_queries.json is embedded once and sent to the same
``match_portfolio_items`` database function the app uses. The production selection logic
(``rank_matches``) then runs at several distance cutoffs, so the sweep needs no extra API calls.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.db import get_client, rpc
from app.services import portfolio
from app.services.portfolio import (
    CANDIDATE_MULTIPLIER,
    RELATIVE_MARGIN,
    WEAK_MATCH_DISTANCE,
    embed_text,
    palette_from_text,
    rank_matches,
)

DEFAULT_QUERIES = ROOT / "data" / "eval" / "retrieval_queries.json"
DEFAULT_REPORT = ROOT / "docs" / "RETRIEVAL_EVAL.md"
DEFAULT_FLORIST_ID = "00000000-0000-0000-0000-000000000001"
LIMIT = 3
SWEEP = [0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70]
MARGINS = [None, 0.20, 0.15, 0.12, 0.10, 0.08, 0.05]
MIN_RELEVANT_IN_CORPUS = 2
FINDINGS_START = "<!-- FINDINGS:START -->"
FINDINGS_END = "<!-- FINDINGS:END -->"
FINDINGS_PLACEHOLDER = "_Findings have not been written yet._"


def is_relevant(item: dict, expect: dict) -> bool:
    """True when the photo's manifest metadata satisfies every key in ``expect``."""
    types = expect.get("arrangement_type")
    if types and item.get("arrangement_type") not in types:
        return False
    colors = expect.get("colors")
    if colors and not set(colors) <= set(item.get("color_tags") or []):
        return False
    partial = expect.get("colors_at_least")
    if partial:
        shared = set(partial["of"]) & set(item.get("color_tags") or [])
        if len(shared) < partial["min"]:
            return False
    flowers = expect.get("flowers")
    return not (flowers and not set(flowers) & set(item.get("flower_tags") or []))


def load_corpus(florist_id: str) -> dict[str, dict]:
    result = (
        get_client()
        .table("portfolio_items")
        .select("id,arrangement_type,color_tags,flower_tags")
        .eq("florist_id", florist_id)
        .execute()
    )
    return {str(row["id"]): row for row in (result.data or [])}


def embed_with_retry(text: str, attempts: int = 4) -> list[float]:
    """The Gemini free tier allows 100 embeddings a minute; wait out a 429 instead of failing."""
    for attempt in range(1, attempts + 1):
        try:
            return embed_text(text)
        except Exception as exc:  # google.genai raises ClientError with code 429
            if "429" not in str(exc) or attempt == attempts:
                raise
            print(f"  rate limited; waiting 30s before retry {attempt}/{attempts - 1}...", file=sys.stderr)
            time.sleep(30)
    raise RuntimeError("unreachable")


def fetch_candidates(florist_id: str, text: str) -> tuple[list[str], list[dict]]:
    """Same call chain as portfolio.search_portfolio, minus the final selection."""
    colors = palette_from_text(text)
    rows = (
        rpc(
            "match_portfolio_items",
            {
                "p_florist_id": florist_id,
                "query_embedding": embed_with_retry(text),
                "match_count": LIMIT * CANDIDATE_MULTIPLIER,
                "required_colors": colors,
            },
        )
        or []
    )
    return colors, rows


def score_query(query: dict, picks: list[dict], corpus: dict[str, dict]) -> dict:
    if query.get("expect_empty"):
        ok = not picks
        return {"hit": ok, "precision": 1.0 if ok else 0.0, "rr": 1.0 if ok else 0.0, "answered": bool(picks)}
    flags = [is_relevant(corpus.get(str(p["id"]), {}), query["expect"]) for p in picks]
    first = next((i for i, flag in enumerate(flags, start=1) if flag), None)
    return {
        "hit": first is not None,
        "precision": (sum(flags) / len(flags)) if flags else 0.0,
        "rr": (1 / first) if first else 0.0,
        "answered": bool(picks),
        "flags": flags,
    }


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def pct(value: float) -> str:
    return f"{value * 100:.0f}%"


def run(queries: list[dict], florist_id: str, corpus: dict[str, dict]) -> list[dict]:
    results = []
    for query in queries:
        colors, rows = fetch_candidates(florist_id, query["text"])
        results.append(
            {
                "query": query,
                "colors": colors,
                "rows": rows,
                "top_distance": min((float(r["distance"]) for r in rows if r.get("distance") is not None), default=None),
            }
        )
    for result in results:
        picks = rank_matches(
            result["rows"], result["colors"], LIMIT, WEAK_MATCH_DISTANCE, RELATIVE_MARGIN
        )
        result["picks"] = picks
        result["score"] = score_query(result["query"], picks, corpus)
    return results


def validate(queries: list[dict], corpus: dict[str, dict]) -> list[str]:
    problems = []
    for query in queries:
        if query.get("expect_empty"):
            continue
        count = sum(is_relevant(item, query["expect"]) for item in corpus.values())
        query["_relevant_in_corpus"] = count
        if count < MIN_RELEVANT_IN_CORPUS:
            problems.append(f"{query['id']}: only {count} relevant photo(s) in the corpus")
    return problems


def category_table(results: list[dict]) -> list[list[str]]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for result in results:
        groups[result["query"]["category"]].append(result)
    rows = []
    for category, items in groups.items():
        scores = [r["score"] for r in items]
        rows.append(
            [
                category,
                str(len(items)),
                pct(mean([float(s["hit"]) for s in scores])),
                pct(mean([s["precision"] for s in scores])),
                f"{mean([s['rr'] for s in scores]):.2f}",
                pct(mean([float(s["answered"]) for s in scores])),
            ]
        )
    on_topic = [r["score"] for r in results if not r["query"].get("expect_empty")]
    rows.append(
        [
            "**all on-topic**",
            str(len(on_topic)),
            pct(mean([float(s["hit"]) for s in on_topic])),
            pct(mean([s["precision"] for s in on_topic])),
            f"{mean([s['rr'] for s in on_topic]):.2f}",
            pct(mean([float(s["answered"]) for s in on_topic])),
        ]
    )
    return rows


def sweep_table(results: list[dict], corpus: dict[str, dict]) -> list[list[str]]:
    on_topic = [r for r in results if not r["query"].get("expect_empty")]
    no_color = [r for r in on_topic if not r["colors"]]
    off_topic = [r for r in results if r["query"].get("expect_empty")]
    rows = []
    def picks_at(result: dict, cutoff: float) -> list[dict]:
        return rank_matches(result["rows"], result["colors"], LIMIT, cutoff)

    def hit(result: dict, cutoff: float) -> float:
        return float(score_query(result["query"], picks_at(result, cutoff), corpus)["hit"])

    def answered(result: dict, cutoff: float) -> float:
        return float(bool(picks_at(result, cutoff)))

    for cutoff in SWEEP:
        marker = " (current)" if abs(cutoff - WEAK_MATCH_DISTANCE) < 1e-9 else ""
        rows.append(
            [
                f"{cutoff:.2f}{marker}",
                pct(mean([hit(r, cutoff) for r in on_topic])),
                pct(mean([hit(r, cutoff) for r in no_color])),
                pct(mean([answered(r, cutoff) for r in no_color])),
                pct(mean([answered(r, cutoff) for r in off_topic])),
            ]
        )
    return rows


def margin_table(results: list[dict], corpus: dict[str, dict]) -> list[list[str]]:
    on_topic = [r for r in results if not r["query"].get("expect_empty")]
    off_topic = [r for r in results if r["query"].get("expect_empty")]
    rows = []
    for margin in MARGINS:
        def scored(result: dict, margin: float | None = margin) -> tuple[dict, list[dict]]:
            picks = rank_matches(result["rows"], result["colors"], LIMIT, WEAK_MATCH_DISTANCE, margin)
            return score_query(result["query"], picks, corpus), picks

        on = [scored(r) for r in on_topic]
        off = [scored(r)[1] for r in off_topic]
        label = "none" if margin is None else f"{margin:.2f}"
        if margin == RELATIVE_MARGIN:
            label += " (current)"
        rows.append(
            [
                label,
                pct(mean([float(s["hit"]) for s, _ in on])),
                pct(mean([s["precision"] for s, _ in on])),
                f"{mean([float(len(p)) for _, p in on]):.2f}",
                pct(mean([float(bool(p)) for p in off])),
            ]
        )
    return rows


def md_table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def per_query_rows(results: list[dict], corpus: dict[str, dict]) -> list[list[str]]:
    rows = []
    for result in results:
        query, score = result["query"], result["score"]
        top = result["top_distance"]
        status = "PASS" if score["hit"] else "FAIL"
        if query.get("expect_empty"):
            shown = "(nothing returned)" if not result["picks"] else "; ".join(
                (p.get("caption") or "")[:60] for p in result["picks"]
            )
        else:
            parts = []
            for pick, flag in zip(result["picks"], score.get("flags", [])):
                meta = corpus.get(str(pick["id"]), {})
                parts.append(f"{'ok' if flag else 'x'} {meta.get('arrangement_type', '?')}")
            shown = ", ".join(parts) if parts else "(nothing returned)"
        rows.append(
            [
                f"`{query['id']}`",
                query["text"],
                ", ".join(result["colors"]) or "-",
                str(query.get("_relevant_in_corpus", "-")),
                f"{top:.3f}" if top is not None else "-",
                shown,
                status,
            ]
        )
    return rows


def existing_findings(report_path: Path) -> str:
    if report_path.exists():
        text = report_path.read_text(encoding="utf-8")
        if FINDINGS_START in text and FINDINGS_END in text:
            return text.split(FINDINGS_START, 1)[1].split(FINDINGS_END, 1)[0].strip()
    return FINDINGS_PLACEHOLDER


def build_report(results: list[dict], corpus: dict[str, dict], findings: str) -> str:
    failures = [r for r in results if not r["score"]["hit"]]
    parts = [
        "# Retrieval evaluation",
        "",
        (f"Generated by `scripts/eval_retrieval.py` on {datetime.now():%Y-%m-%d %H:%M}. "
        "Do not edit outside the findings block; re-running the script overwrites everything else."),
        "",
        f"- Photos in the evaluated portfolio: {len(corpus)}",
        f"- Queries: {len(results)} (from `data/eval/retrieval_queries.json`)",
        f"- Results per query: top {LIMIT}, one photo per distinct caption",
        (f"- Production cutoff `WEAK_MATCH_DISTANCE`: {WEAK_MATCH_DISTANCE} "
        "(cosine distance; ignored when the query names colors)"),
        ("- Ground truth: a returned photo is relevant when its manifest `arrangement_type`, `colors` "
        "and `flowers` satisfy the query's expectation."),
        "",
        ("Metrics: **hit@3** = at least one relevant photo in the top 3; **precision@3** = share of "
        "returned photos that are relevant (0 when nothing is returned); **MRR** = mean of 1 / rank of "
        "the first relevant photo; **answered** = returned at least one photo. For off-topic queries, "
        "a pass means nothing was returned."),
        "",
        "## Findings",
        "",
        FINDINGS_START,
        findings,
        FINDINGS_END,
        "",
        "## Results by category",
        "",
        md_table(["category", "queries", "hit@3", "precision@3", "MRR", "answered"], category_table(results)),
        "",
        "## Cutoff sweep",
        "",
        ("Re-ranks the same database results at each cutoff. Queries that name a color skip the cutoff, "
        "so the cutoff-sensitive columns use only queries without colors."),
        "",
        md_table(
            [
                "cutoff",
                "hit@3 (all on-topic)",
                "hit@3 (no-color on-topic)",
                "answered (no-color on-topic)",
                "off-topic wrongly answered",
            ],
            sweep_table(results, corpus),
        ),
        "",
        "## Relative margin sweep",
        "",
        ("Drops results whose distance exceeds the best result's distance plus the margin (at the "
        "production cutoff). Partial or no color matches only; full color matches are always kept."),
        "",
        md_table(
            ["margin", "hit@3", "precision@3", "avg results returned", "off-topic wrongly answered"],
            margin_table(results, corpus),
        ),
        "",
        "## Per-query results",
        "",
        ("`relevant` is the number of photos in the portfolio that satisfy the expectation. `top dist` is the "
        "closest database result before the cutoff. In `returned`, ok/x marks relevance and shows the "
        "photo's arrangement type."),
        "",
        md_table(
            ["id", "query", "colors", "relevant", "top dist", "returned", "result"],
            per_query_rows(results, corpus),
        ),
        "",
        f"## Failures ({len(failures)})",
        "",
    ]
    if failures:
        for result in failures:
            query = result["query"]
            parts.append(f"### `{query['id']}`: {query['text']}")
            parts.append("")
            if query.get("expect_empty"):
                parts.append("Expected nothing, but returned:")
            else:
                parts.append(f"Expected: `{json.dumps(query['expect'])}`. Returned:")
            parts.append("")
            if not result["picks"]:
                parts.append("- (nothing returned)")
            for pick in result["picks"]:
                meta = corpus.get(str(pick["id"]), {})
                parts.append(
                    f"- {pick.get('caption')} [{meta.get('arrangement_type')}; "
                    f"colors {meta.get('color_tags')}] distance {float(pick.get('distance') or 0):.3f}"
                )
            parts.append("")
    else:
        parts.append("None.")
        parts.append("")
    return "\n".join(parts).rstrip() + "\n"


def print_summary(results: list[dict], corpus: dict[str, dict]) -> None:
    print(md_table(["category", "queries", "hit@3", "precision@3", "MRR", "answered"], category_table(results)))
    print()
    print(
        md_table(
            ["cutoff", "hit@3 all", "hit@3 no-color", "answered no-color", "off-topic answered"],
            sweep_table(results, corpus),
        )
    )
    print()
    for result in results:
        status = "PASS" if result["score"]["hit"] else "FAIL"
        top = result["top_distance"]
        print(f"{status}  {result['query']['id']:<32} top={top if top is None else round(top, 3)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--queries", type=Path, default=DEFAULT_QUERIES)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--no-report", action="store_true", help="print results only; do not write the report file")
    parser.add_argument("--florist-id", default=DEFAULT_FLORIST_ID)
    args = parser.parse_args()

    UUID(args.florist_id)
    queries = json.loads(args.queries.read_text(encoding="utf-8"))["queries"]
    corpus = load_corpus(args.florist_id)
    if not corpus:
        print("No portfolio items found for this florist. Run scripts/ingest.py --apply first.", file=sys.stderr)
        return 1

    problems = validate(queries, corpus)
    if problems:
        print("Query set problems (fix the query or its expectation):", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1

    print(f"Evaluating {len(queries)} queries against {len(corpus)} photos (cutoff {portfolio.WEAK_MATCH_DISTANCE})...")
    results = run(queries, args.florist_id, corpus)
    print_summary(results, corpus)

    if not args.no_report:
        findings = existing_findings(args.report)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(build_report(results, corpus, findings), encoding="utf-8")
        print(f"\nWrote {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
