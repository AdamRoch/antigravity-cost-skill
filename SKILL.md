---
name: cost
description: >-
  Calculate token usage, prompt cache hit rate, and equivalent pay-as-you-go
  API cost for the current conversation, any specified conversation ID, or an
  entire swarm/subagent tree. Use when the user invokes /cost or asks about
  token usage, cache rate, or API cost for a session or swarm.
---

# Session & Swarm Cost (`/cost`)

Report exact token usage, prompt cache hit rate, and equivalent pay-as-you-go API cost from Antigravity's local `transcript.jsonl` logs.

## How to Run

1. **Pick the target conversation ID:**
   - Default to the current conversation ID (from `<user_information>`).
   - If invoked from a `/btw` side question asking about the main thread or swarm, use the parent conversation ID noted in the side-question system message.
   - If the user asks about the side chat itself, pass the side chat's own conversation ID with `--no-children`.
   - If the user references another session ID, pass that ID instead.

2. **Run the calculator script** ([calc_cost.py](./scripts/calc_cost.py)) located in this skill's `scripts/` directory (resolved relative to this `SKILL.md` file):
   ```bash
   python3 <skill_dir>/scripts/calc_cost.py <conversation-id>
   ```
   - Automatically recurses into any swarm workers (`swarm add`) and subagents (`invoke_subagent`) spawned by that conversation.
   - Pass `--no-children` to measure only the single conversation, `--json` for machine-readable output, or `--brain-dir <path>` if Antigravity's app data directory is in a custom location.

3. **Handle unknown or stale model prices:**
   - If the script flags an `UNPRICED` model, look up its current Standard Global pay-as-you-go per-million-token rates (uncached input, cache read, output) via web search before quoting a dollar figure, and note the rates used.
   - In `transcript.jsonl`, `input_tokens` is **uncached input**, so:
     - `total_input = input_tokens + cache_read_tokens`
     - `total_tokens = input_tokens + cache_read_tokens + output_tokens`
     - `cache_rate = cache_read_tokens / total_input`

4. **Format the reply concisely:**
   - Lead with the **total tokens**, **cache rate**, and **estimated API cost** (showing **workers-only** and **with coordinator** separately when a swarm or subagents are present).
   - Include a compact per-member or per-model table when there are multiple members/models or the user asks for detail.
   - Note briefly that the dollar figure is an equivalent pay-as-you-go API estimate.
