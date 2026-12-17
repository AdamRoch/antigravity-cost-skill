# antigravity-cost-skill (`/cost`)

i wanted to be able to consistently check the token volume and equivalent api cost of a session, similar to what I used to do in claude code. this is it!

An Antigravity agent skill that reads local `transcript.jsonl` logs and reports total tokens, prompt cache hit rate, per-member breakdown, and equivalent pay-as-you-go API cost for a single session, a subagent tree, or an entire `/swarm`.

I'd usually run it along with /btw: 
/btw /cost 

## Install

### Global (available in all workspaces)

```bash
git clone https://github.com/AdamRoch/antigravity-cost-skill.git ~/.gemini/config/skills/cost
```

### Per-workspace

```bash
git clone https://github.com/AdamRoch/antigravity-cost-skill.git .agents/skills/cost
```

Requires Python 3.10+ (standard library only, zero external dependencies).

## Usage

In Antigravity chat:

- **`/cost`**: report token usage, cache rate, and equivalent API cost for the current session (including any swarm workers or subagents it spawned).
- **`/btw /cost`**: check the main conversation's cost in a side-chat without adding turns to the main thread's context.
- **`/cost <conversation-id>`**: inspect any past session by UUID.

Or run the helper directly from a terminal:

```bash
python3 ~/.gemini/config/skills/cost/scripts/calc_cost.py <conversation-id>
python3 ~/.gemini/config/skills/cost/scripts/calc_cost.py <conversation-id> --no-children
python3 ~/.gemini/config/skills/cost/scripts/calc_cost.py <conversation-id> --json
```

## Example Output

```text
MEMBER                 TOKENS  CACHE%  UNCACHED_IN    CACHE_READ    OUTPUT   API_COST
-------------------------------------------------------------------------------------
root                1,265,117   78.7%      262,372       971,282    31,463      $1.40
researcher          4,772,155   95.0%      233,582     4,458,647    79,926      $2.57
implementer         9,092,701   96.3%      335,290     8,632,793   124,618      $4.17
verifier           18,621,848   97.3%      491,507    18,007,605   122,736      $6.02
-------------------------------------------------------------------------------------
WORKERS_ONLY       32,486,704   96.7%    1,060,379    31,099,045   327,280     $12.76
TOTAL              33,751,821   96.0%    1,322,751    32,070,327   358,743     $14.16

Cost breakdown (TOTAL): $3.97 uncached input + $4.81 cache reads + $5.38 output
```

## How It Calculates Numbers

Antigravity writes per-turn token counts to `~/.gemini/antigravity/brain/<conversation-id>/.system_generated/logs/transcript.jsonl` on each `PLANNER_RESPONSE` entry. Because `input_tokens` records uncached input:

- `total_input = input_tokens + cache_read_tokens`
- `total_tokens = input_tokens + cache_read_tokens + output_tokens`
- `cache_rate = cache_read_tokens / total_input`

When a conversation spawns swarm workers or subagents, `calc_cost.py` recursively discovers their `conversation_id`s from tool outputs and rolls them up into both `WORKERS_ONLY` and `TOTAL`.

## Model Pricing

Rates live in `PRICING_PER_1M` at the top of [`scripts/calc_cost.py`](./scripts/calc_cost.py) as `(uncached_input, cache_read, output)` USD per 1M tokens. If a transcript uses a model not in that dictionary, the script marks it `UNPRICED` so the agent looks up current pricing instead of guessing.

Dollar totals are equivalent pay-as-you-go API estimates for reference and research, even if your Antigravity account runs on a subscription plan.

## License

MIT
