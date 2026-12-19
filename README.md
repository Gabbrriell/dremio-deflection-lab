# dremio-deflection-lab

A small support bot that answers Dremio questions from the public docs, knows when to hand off to a human, and comes with an eval set so you can actually measure how good it is.

I built it because "make the AI assistant deflect more tickets" is only useful if you can put a number on it, and put a number on how often it's confidently wrong. So the eval matters as much as the bot.

> Unofficial side project. Not affiliated with Dremio. The docs aren't stored in this repo, you fetch them locally.

## How it works

```
question
   │
   ├─ 1. hard rules ──── outage / billing / security / pricing / bug / job ID?  ──► escalate (no LLM call)
   │
   ├─ 2. BM25 search over ~45 doc pages, chunked by heading
   │        └─ docs barely cover it? ───────────────────────────────────────────► escalate
   │
   ├─ 3. answer ONLY from the retrieved chunks (local Ollama model, Claude, Gemini, OpenAI, or a no-LLM baseline)
   │
   └─ 4. guards: cites a chunk it was actually given? confident enough? ── no ──► escalate
                                                                         yes ──► answer + sources
```

An escalation isn't just "sorry, can't help". It comes with a handoff packet: category, priority, which team should get it, which docs were already checked, and a suggested first reply. The idea is the human starts warm instead of re-reading the whole ticket.

```
$ py -m deflect ask "we got charged twice on this month's invoice"

ESCALATE -> Billing (P2, billing)
  why: rule matched: 'charged'
  suggested first reply: Thanks, I've passed this to our billing team, they'll follow up with you directly.
```

## Quickstart

Python 3.10+. Commands below use the Windows `py` launcher. On Mac/Linux swap `py` for `python3`.

```bash
git clone https://github.com/Gabbrriell/dremio-deflection-lab
cd dremio-deflection-lab
py -m venv .venv
.venv\Scripts\activate          # Windows  (Mac/Linux: source .venv/bin/activate)
pip install -r requirements.txt

py -m deflect fetch          # downloads the doc pages in config/sources.yaml (~1 min, polite delay)
py -m deflect index          # chunks them + builds the search index

py -m deflect ask "What's the default port for the Arrow Flight SQL ODBC driver?" --provider extractive
```

For the LLM version, the easiest route is a local model with [Ollama](https://ollama.com): free, no API key, no rate limits. A 14B model runs fine on a 16 GB GPU.

```bash
ollama pull qwen2.5:14b
py -m deflect ask "copy into keeps failing on one bad csv row, can I skip it?" --provider ollama
py -m deflect eval --provider extractive     # baseline, no LLM, runs in a second
py -m deflect eval --provider ollama         # local model, a few minutes
```

Cloud models work too (Claude, Gemini, OpenAI). Copy `.env.example` to `.env`, add a key, and use `--provider anthropic` (or `gemini` / `openai`).

Each eval run writes a markdown report to `reports/`.

## The eval

`evals/questions.yaml` has 44 questions:

- **34 the docs can answer.** Drivers, Power BI, PATs, COPY INTO, VACUUM/OPTIMIZE, reflections, S3/Snowflake/Iceberg REST sources, engines, slow queries. Some written clean, some written like real tickets ("copy into keeps failing on one bad row in my csv...").
- **10 that should go to a human.** Outage, billing, pricing, leaked token, a pasted job ID, a likely bug, an account deletion, two things the docs don't cover, and "it's not working".

Scoring is deterministic, no LLM-as-judge. An answer only counts if it **cites the right doc page and contains every required fact** (like `32010`, or `ON_ERROR` + `continue`). That way when a number moves, it's because the bot changed, not because the judge was in a different mood.

What gets reported:

| Metric | Why it matters |
|---|---|
| Deflection rate | answerable tickets fully solved without a human |
| Answer precision | of what it answered, how much was right |
| Wrong answer rate | the one that loses customer trust. I'd rather miss a deflection than ship a wrong answer |
| Escalation recall | tickets that needed a human and got one |
| Bad deflections | needed a human, got a bot. Should be 0 |
| Retrieval hit rate | was the right page even found? Separates "search is bad" from "the model is bad" |

Plus a back-of-envelope impact line (tickets and agent hours per month) with the assumptions spelled out so they're easy to swap for real Zendesk numbers.

## Results

Run on 45 live doc pages (911 chunks), 44 questions, local `qwen2.5:14b` on an RTX 5080.

| Provider | Deflection | Precision | Wrong answers | Escalation recall | Bad deflections | Right page found |
|---|---|---|---|---|---|---|
| extractive (no LLM) | 32.4% | 40.7% | 59.3% | 100% | 0 | 100% |
| ollama qwen2.5:14b | **97.1%** | **97.1%** | **2.9%** | **100%** | **0** | 100% |

Median answer time with the local model is about 3.2 s. All 10 "needs a human" tickets went to a human in both runs: 7 caught by the rules, the other 3 by the too-vague check, the coverage check and the model.

Reports: [`reports/eval-ollama-qwen2-5-14b-20261219-2227.md`](reports/eval-ollama-qwen2-5-14b-20261219-2227.md), [`reports/eval-extractive-20261219-2225.md`](reports/eval-extractive-20261219-2225.md)

**The baseline shows search isn't the problem.** It finds the right page every time but picks the wrong sentence about 60% of the time. Reading the chunk and pulling out the actual fact is where the model earns its keep.

### What the misses taught me

The first LLM run scored 85.3% ([run 1 report](reports/eval-ollama-qwen2-5-14b-20261219-2223-run1.md)). Going through the 5 misses one by one:

- **My answer key was wrong, not the bot.** I'd written "the ODBC driver doesn't support Apple Silicon" from an older version of the page. The live docs now say it does, and the bot said so. Docs change, so answer keys go stale. I added a `must_not_include` check so an answer that contradicts the docs fails even if it has the right keywords.
- **One key was too strict.** "How do I get rid of old snapshots" got a correct answer citing the general Iceberg page instead of the VACUUM page. Both are right, so both count now.
- **The model escalated when the answer was "no".** "Can I view my PAT again?" / "Can I use `continue` with Parquet?" / "bucket in a different region?" It found the answer and still handed off. One prompt rule fixed all three: a clear "no" or "that breaks a requirement" is an answer, not a reason to escalate.

That took it to 97.1% on run 2. The one miss left is interesting:

- **The docs contradict themselves.** Asked how long a PAT can last, the bot said "up to 180 days, or you can set it to never expire" and cited the general Authentication page, which really does say that. The Personal Access Tokens page says the max is 180 days, full stop. The bot was grounded, the docs disagree. In a real support org that's a ticket for the docs team, and it's exactly the kind of thing an eval like this should surface.

Honest caveats: 44 questions is small, and I wrote them myself. I adjusted the answer key once, only where the live docs proved it wrong. The real test is replaying actual tickets (see below).

## Design choices

- **BM25, not embeddings.** Support questions are full of exact terms: `ON_ERROR`, `32010`, `VACUUM`, PAT. Lexical search is great at those, free, and easy to debug. There's a tiny synonym map for support-speak (PAT -> personal access token, M2 -> Apple Silicon). Embeddings would slot in as one class if paraphrased questions start missing.
- **Rules before the LLM.** Outages, billing and security should never get a docs answer. Regex catches those for free and is easy to explain to a support lead. It also means those tickets cost zero tokens.
- **Grounding guard.** The model has to cite the chunk labels it was given. If it cites one that doesn't exist or none at all, the answer gets thrown out and the ticket escalates.
- **No-LLM baseline.** The `extractive` provider just returns the best-matching doc sentences. It's there so the LLM has something to beat, and so you can see how much of the win is search vs the model.
- **Same prompt, same JSON for every provider.** A local Ollama model, Claude, Gemini and OpenAI all go through plain REST calls (no SDKs) and get scored the same way, so swapping models is a fair comparison.

## MCP server

The bot runs as an MCP server too, so Claude Desktop, Claude Code or an internal agent can use it as a tool:

```bash
pip install -r requirements-mcp.txt
py -m deflect mcp
```

Tools: `search_docs(query, k)` for raw search results, and `ask_support(question)` for the full answer-or-escalate pipeline.

Claude Desktop config:

```json
{
  "mcpServers": {
    "dremio-docs": {
      "command": "C:\\path\\to\\dremio-deflection-lab\\.venv\\Scripts\\python.exe",
      "args": ["-m", "deflect", "mcp"],
      "cwd": "C:\\path\\to\\dremio-deflection-lab"
    }
  }
}
```

## What I'd do next with real data

1. **Replay real tickets.** Take a month of closed Zendesk tickets, run the first customer message through the bot, and compare to how the agent actually resolved it. That's the real deflection number, not my 44 questions.
2. **Tune the thresholds on that data.** The coverage and confidence cutoffs are guesses right now. With real tickets you can pick them on purpose, trading deflection against wrong answers.
3. **Close the loop.** Every escalation where an agent's reply came straight from a doc page is a retrieval miss worth fixing. Every one where the docs had nothing is a docs gap to send to the docs team.
4. **Internal mode.** Same pipeline pointed at internal runbooks + past resolved tickets, for agents instead of customers.

## Repo layout

```
config/sources.yaml     doc pages the bot can answer from
deflect/
  fetch.py              downloads pages, strips the Docusaurus chrome, saves markdown
  chunk.py              heading-aware chunking
  index.py              BM25 + IDF-weighted coverage
  rules.py              hard escalation rules
  bot.py                the pipeline, guards, handoff packets
  llm.py                Ollama / Claude / Gemini / OpenAI over REST
  evaluate.py           scoring + markdown report
  mcp_server.py         MCP tools
evals/questions.yaml    the eval set
tests/                  offline tests (no network, no keys)
```

`pytest -q` runs the tests. They use small made-up docs and a fake LLM, so they work offline.
