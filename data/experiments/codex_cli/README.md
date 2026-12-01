# Codex CLI verifier

Codex CLI 0.147.0 ran GPT-5.6 Sol at medium effort using a ChatGPT account. Each of six fresh, read-only sessions received one complete structured article and that article's six claims. No gold annotations or model outputs were copied to the session directories. The prompt restricted reading to `article.json` and `claims.json`. Plugins and web search were disabled.

`predictions.jsonl` contains all 36 outputs. `tool_calls.jsonl` records commands, status and output sizes, omitting session identifiers and repeated article contents. The observed commands read the supplied article and claims. `manifest.json` records the six CLI `turn.completed` usage objects and the token-price calculation. Two model availability probes failed before any predictions. Their responses are excluded.

The equivalent API estimate is USD 1.109 at the documented short-context rates of USD 4 per million uncached input tokens, USD 0.40 cached input and USD 20 output. The CLI reported no cache-write tokens. Reasoning tokens are already part of output. This is a reference calculation at the published rate, not a ChatGPT subscription debit.

The protocol differs from the one-claim API and SciAudit agent runs. Claims within an article share context, tools and a session. Codex is a separate comparison condition.
