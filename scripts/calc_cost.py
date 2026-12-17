#!/usr/bin/env python3
"""Calculate token usage, cache hit rate, and estimated API cost from Antigravity transcripts."""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sys
from collections import defaultdict
from dataclasses import dataclass


def default_brain_dir() -> pathlib.Path:
    app_data = os.environ.get("ANTIGRAVITY_APP_DATA_DIR")
    if app_data:
        return pathlib.Path(app_data).expanduser() / "brain"
    return pathlib.Path.home() / ".gemini" / "antigravity" / "brain"


# Standard Global pay-as-you-go USD per 1M tokens: (uncached_input, cache_read, output)
# Checked against lowercase prefix matches (longest prefix wins).
# Update rates as model pricing evolves; unknown models are flagged as UNPRICED.
PRICING_PER_1M: dict[str, tuple[float, float, float]] = {
    "gemini-4-neon": (3.00, 0.15, 15.00),
    "gemini-2.5-pro": (1.25, 0.3125, 10.00),
    "gemini-2.5-flash-lite": (0.10, 0.025, 0.40),
    "gemini-2.5-flash": (0.30, 0.075, 2.50),
    "claude-opus-4": (15.00, 1.50, 75.00),
    "claude-sonnet-4": (3.00, 0.30, 15.00),
    "claude-3-7-sonnet": (3.00, 0.30, 15.00),
    "claude-3-5-sonnet": (3.00, 0.30, 15.00),
}

UUID_RE = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
CHILD_ID_RE = re.compile(
    rf'"(?:conversation_id|conversationId)"\s*:\s*"({UUID_RE})"', re.IGNORECASE
)
NAME_RE = re.compile(r'"name"\s*:\s*"([^"]+)"')
ROLE_RE = re.compile(r'"role"\s*:\s*"([^"]+)"')


@dataclass
class Usage:
    uncached_input: int = 0
    cache_read: int = 0
    output: int = 0
    turns: int = 0

    def add(self, other: "Usage") -> None:
        self.uncached_input += other.uncached_input
        self.cache_read += other.cache_read
        self.output += other.output
        self.turns += other.turns

    @property
    def total_input(self) -> int:
        return self.uncached_input + self.cache_read

    @property
    def total_tokens(self) -> int:
        return self.uncached_input + self.cache_read + self.output

    @property
    def cache_rate(self) -> float:
        return (self.cache_read / self.total_input * 100.0) if self.total_input else 0.0


def lookup_price(model: str) -> tuple[float, float, float] | None:
    m = (model or "").lower()
    best_key = ""
    for prefix in PRICING_PER_1M:
        if m.startswith(prefix) and len(prefix) > len(best_key):
            best_key = prefix
    return PRICING_PER_1M[best_key] if best_key else None


def calc_usd(usage: Usage, rates: tuple[float, float, float]) -> tuple[float, float, float, float]:
    r_in, r_cache, r_out = rates
    c_in = usage.uncached_input / 1_000_000 * r_in
    c_cache = usage.cache_read / 1_000_000 * r_cache
    c_out = usage.output / 1_000_000 * r_out
    return c_in, c_cache, c_out, c_in + c_cache + c_out


def transcript_path(brain_dir: pathlib.Path, cid: str) -> pathlib.Path:
    return brain_dir / cid / ".system_generated" / "logs" / "transcript.jsonl"


def parse_conversation(
    brain_dir: pathlib.Path, cid: str
) -> tuple[dict[str, Usage], list[tuple[str, str]]]:
    """Return (per_model_usage, [(child_cid, label), ...]) for one conversation."""
    path = transcript_path(brain_dir, cid)
    by_model: dict[str, Usage] = defaultdict(Usage)
    children: list[tuple[str, str]] = []
    seen_children: set[str] = {cid}

    if not path.exists():
        return by_model, children

    with path.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue

            entry_type = obj.get("type")
            if entry_type == "PLANNER_RESPONSE":
                model = obj.get("model") or "unknown"
                u = by_model[model]
                u.uncached_input += int(obj.get("input_tokens") or 0)
                u.cache_read += int(obj.get("cache_read_tokens") or 0)
                u.output += int(obj.get("output_tokens") or 0)
                u.turns += 1
            elif entry_type != "USER_INPUT":
                content = obj.get("content")
                if isinstance(content, str) and (
                    "conversation_id" in content or "conversationId" in content
                ):
                    for match in CHILD_ID_RE.finditer(content):
                        child_cid = match.group(1)
                        if child_cid in seen_children:
                            continue
                        if not transcript_path(brain_dir, child_cid).exists():
                            continue
                        window = content[max(0, match.start() - 250) : match.end() + 120]
                        nm = NAME_RE.search(window) or ROLE_RE.search(window)
                        label = nm.group(1) if nm else child_cid[:8]
                        seen_children.add(child_cid)
                        children.append((child_cid, label))

    return by_model, children


def summarize_models(by_model: dict[str, Usage]) -> dict:
    total = Usage()
    cost_in = cost_cache = cost_out = 0.0
    unpriced: list[str] = []
    models_out: dict[str, dict] = {}

    for model, u in sorted(by_model.items()):
        total.add(u)
        rates = lookup_price(model)
        if rates is None:
            unpriced.append(model)
            c_total = None
        else:
            ci, cc, co, ct = calc_usd(u, rates)
            cost_in += ci
            cost_cache += cc
            cost_out += co
            c_total = round(ct, 4)
        models_out[model] = {
            "turns": u.turns,
            "uncached_input": u.uncached_input,
            "cache_read": u.cache_read,
            "output": u.output,
            "total_tokens": u.total_tokens,
            "cache_rate_pct": round(u.cache_rate, 2),
            "cost_usd": c_total,
        }

    return {
        "turns": total.turns,
        "uncached_input": total.uncached_input,
        "cache_read": total.cache_read,
        "output": total.output,
        "total_tokens": total.total_tokens,
        "cache_rate_pct": round(total.cache_rate, 2),
        "cost_usd": None
        if unpriced
        else round(cost_in + cost_cache + cost_out, 4),
        "cost_breakdown_usd": None
        if unpriced
        else {
            "uncached_input": round(cost_in, 4),
            "cache_read": round(cost_cache, 4),
            "output": round(cost_out, 4),
        },
        "unpriced_models": unpriced,
        "models": models_out,
    }


def fmt_usd(val: float | None) -> str:
    return "UNPRICED" if val is None else f"${val:,.2f}"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compute Antigravity conversation/swarm token usage and equivalent API cost."
    )
    parser.add_argument("conversation_ids", nargs="+", help="One or more conversation UUIDs.")
    parser.add_argument(
        "--brain-dir",
        type=pathlib.Path,
        default=default_brain_dir(),
        help="Path to Antigravity brain directory (default: ~/.gemini/antigravity/brain).",
    )
    parser.add_argument(
        "--no-children",
        action="store_true",
        help="Do not recurse into spawned swarm workers or subagents.",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args()

    queue: list[tuple[str, str, bool]] = [
        (cid, "root" if len(args.conversation_ids) == 1 else cid[:8], True)
        for cid in args.conversation_ids
    ]
    visited: set[str] = set()
    members: list[dict] = []
    all_models: dict[str, Usage] = defaultdict(Usage)
    child_models: dict[str, Usage] = defaultdict(Usage)

    while queue:
        cid, label, is_root = queue.pop(0)
        if cid in visited:
            continue
        visited.add(cid)

        by_model, children = parse_conversation(args.brain_dir, cid)
        for m, u in by_model.items():
            all_models[m].add(u)
            if not is_root:
                child_models[m].add(u)

        summary = summarize_models(by_model)
        members.append({"label": label, "conversation_id": cid, "is_root": is_root, **summary})

        if not args.no_children:
            for child_cid, child_label in children:
                if child_cid not in visited:
                    queue.append((child_cid, child_label, False))

    overall = summarize_models(all_models)
    workers_only = (
        summarize_models(child_models) if any(not m["is_root"] for m in members) else None
    )

    if args.json:
        print(
            json.dumps(
                {"members": members, "workers_only": workers_only, "overall": overall},
                indent=2,
            )
        )
        return 0

    print(
        f"{'MEMBER':16s} {'TOKENS':>12s} {'CACHE%':>7s} {'UNCACHED_IN':>12s} "
        f"{'CACHE_READ':>13s} {'OUTPUT':>9s} {'API_COST':>10s}"
    )
    print("-" * 85)
    for m in members:
        print(
            f"{m['label'][:16]:16s} {m['total_tokens']:>12,} {m['cache_rate_pct']:>6.1f}% "
            f"{m['uncached_input']:>12,} {m['cache_read']:>13,} {m['output']:>9,} {fmt_usd(m['cost_usd']):>10s}"
        )
    print("-" * 85)
    if workers_only:
        print(
            f"{'WORKERS_ONLY':16s} {workers_only['total_tokens']:>12,} {workers_only['cache_rate_pct']:>6.1f}% "
            f"{workers_only['uncached_input']:>12,} {workers_only['cache_read']:>13,} {workers_only['output']:>9,} {fmt_usd(workers_only['cost_usd']):>10s}"
        )
    print(
        f"{'TOTAL':16s} {overall['total_tokens']:>12,} {overall['cache_rate_pct']:>6.1f}% "
        f"{overall['uncached_input']:>12,} {overall['cache_read']:>13,} {overall['output']:>9,} {fmt_usd(overall['cost_usd']):>10s}"
    )

    if overall["unpriced_models"]:
        print(
            f"\nWARNING: Unpriced model(s): {', '.join(overall['unpriced_models'])}",
            file=sys.stderr,
        )
    elif overall["cost_breakdown_usd"]:
        b = overall["cost_breakdown_usd"]
        print(
            f"\nCost breakdown (TOTAL): ${b['uncached_input']:.2f} uncached input + "
            f"${b['cache_read']:.2f} cache reads + ${b['output']:.2f} output"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
