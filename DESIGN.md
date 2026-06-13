# Design Decisions (ADR)

This document records the *why* behind TradeMCP's design. It doubles as a map of the trade-offs an interviewer is likely to probe. Each section is a decision, the alternatives considered, and the reasoning.

---

## 1. Why MCP instead of a plain REST API?

A REST API would expose the same data, so why MCP?

- **Tool discovery.** MCP clients query the server for its tools and schemas at runtime. An agent doesn't need hardcoded knowledge of endpoints — it discovers `trade_get_indicators` and its input schema dynamically. A REST API needs an OpenAPI spec *plus* glue code to turn endpoints into agent-callable tools.
- **Standardization.** Any MCP-compatible host (Claude Desktop, IDEs, custom agents) can use this server with no bespoke integration. That's the actual value proposition of the protocol: write the server once, use it from any host.
- **Built-in semantics for tools vs. resources vs. prompts.** The protocol distinguishes "things the model calls to act" (tools) from "data the model reads" (resources). A REST API has no such vocabulary.

**Trade-off:** MCP is younger and the ecosystem is smaller. For a purely machine-to-machine integration with no agent in the loop, REST is still the right call. MCP earns its place specifically when an LLM is the consumer.

---

## 2. Tools vs. Resources — why is everything a tool here?

MCP offers three primitives:

| Primitive | Meaning | Controlled by |
|---|---|---|
| **Tools** | Model-invoked actions/queries with validated args | the model |
| **Resources** | Readable data addressed by URI template | the application |
| **Prompts** | Reusable prompt templates | the user |

Phase 1 uses **tools** for everything because each query takes parameters (`symbol`, `run_id`, pagination) and benefits from schema validation. Indicators for a symbol is a *parameterized query*, which is a tool's sweet spot.

Backtest reports are the natural candidate to *also* expose as **resources** (e.g. `backtest://runs/{run_id}`) — they're static once generated and addressable by ID. That's a deliberate Phase 2 item, called out so the distinction is demonstrable rather than accidental.

---

## 3. How is bad / hallucinated model input handled?

Three layers, failing fast and cheap:

1. **Pydantic schema validation** (`models.py`). Wrong types, missing fields, out-of-range pagination, and unexpected extra fields (`extra="forbid"`) are all rejected before any logic runs. The `Field` descriptions also *are* the schema the model sees, so good descriptions reduce malformed calls in the first place.
2. **Domain validation** in the provider. A syntactically valid but nonexistent symbol (`"NOTREAL"`) raises `KeyError`, which becomes an actionable message.
3. **Actionable error messages** (`errors.py`). Every error tells the agent what to do next — e.g. an unknown `run_id` says *"Call trade_list_backtests to see valid run IDs."* Vague errors degrade tool-use reliability because the model reads them and decides its next step.

---

## 4. Read/write separation and the human-in-the-loop gate

The single most important decision. Read tools (`readOnlyHint: true`) are safe to call freely. Anything that moves capital is deliberately **not** in Phase 1, and when it lands in Phase 2 it will:

- be annotated `readOnlyHint: false`, `destructiveHint: true`
- require an out-of-band human confirmation (Telegram approval) before execution
- write an audit log entry (who/what/when/result) for every attempt, approved or not

**Why out-of-band approval rather than a confirmation argument on the tool?** If approval were just a `confirm=true` parameter, the model could set it itself — the human is no longer in the loop. Routing approval through a separate channel the model cannot access is what makes the gate real. This maps directly to the production concern every team putting agents near money or infrastructure is wrestling with.

---

## 5. Transport: stdio vs. streamable HTTP

Both are supported, selected by env var.

- **stdio** (default): the server runs as a subprocess of the client. Simplest for local single-user tools; no network surface. This is how Claude Desktop launches local servers.
- **streamable HTTP**: for remote/multi-client access. Stateless request handling scales horizontally more easily than stateful streaming sessions.

**Trade-off:** stdio can't serve multiple independent clients and ties lifecycle to the parent process. HTTP adds auth/transport concerns (out of scope for Phase 1) but is the path to a hosted, multi-user deployment.

---

## 6. Synchronous-looking tools, async underneath

All tools are `async def`. Even though the simulated provider returns instantly, the interface is async so a live provider doing network I/O to a brokerage doesn't block the event loop. Designing the interface async from day one avoids a painful sync→async migration when real latency arrives.

For genuinely slow operations (a long backtest), the intended pattern is progress reporting via the MCP `Context` object rather than blocking — a Phase 3 concern noted here so the latency story is intentional.

---

## 7. Output format: why both markdown and JSON?

Every tool defaults to **markdown** and offers **json**. Markdown is compact and readable, which matters because every token a tool returns costs the agent context-window budget — so the markdown formatters humanize timestamps and drop verbose metadata. JSON is offered for programmatic consumers that need complete structured data. One shared formatting module keeps this consistent and DRY.

---

## 8. Provider abstraction (dependency inversion)

`MarketDataProvider` is an abstract base class; the tools depend on it, not on any concrete source. This is the seam that lets:

- CI and demos run on deterministic simulated data with zero credentials
- production swap in a live `KiteMarketDataProvider` by changing one line

Without this boundary, test/demo data sourcing would leak into the tool layer and every tool would need conditional logic for "are we live or simulated?" — exactly the coupling the abstraction removes.

---

## Likely interview questions this design answers

- *"What's the difference between tools, resources, and prompts?"* → §2
- *"How do you prevent an agent from doing something destructive?"* → §4
- *"What happens on a malformed tool call?"* → §3
- *"How would you scale this to many clients?"* → §5
- *"Why MCP over just building an API?"* → §1
- *"A tool call takes 30 seconds — does it block everything?"* → §6
- *"How do you keep tool outputs from flooding the context window?"* → §7
- *"How do you test something that depends on live market data?"* → §8
