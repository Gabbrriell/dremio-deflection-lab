# Eval report: ollama-qwen2.5:14b

Run at 20261219-2223 UTC on 44 questions (34 answerable from docs, 10 that should go to a human).

| Metric | Value | What it means |
|---|---|---|
| Deflection rate | 85.3% | answerable questions the bot got fully right (cited the right page + had every fact) |
| Answer precision | 93.5% | of everything it answered, how much was right |
| Wrong answer rate | 6.5% | of everything it answered, how much was wrong or shouldn't have been answered. The scary one |
| Escalation recall | 100.0% | tickets that needed a human and got one |
| Bad deflections | 0 | needed a human, got a bot answer instead |
| Missed deflections | 3 | answerable, but the bot handed off anyway |
| Retrieval hit rate | 97.1% | right page was in the top 5 chunks |
| Median latency | 3375 ms | |

## Back-of-envelope impact

Assumptions (swap in real Zendesk numbers): 300 doc-answerable tickets/month, 20 min of agent time each.
At this deflection rate that's ~256 tickets/month and ~85.3 agent hours/month back.

## Misses

- **odbc-apple-silicon** (wrong_answer): does the flight sql odbc driver work on my M2 macbook (apple silicon)?
  - missing: intel / not supported / isn't supported / is not supported / doesn't support / does not support
  - bot said: Yes, the Arrow Flight SQL ODBC driver works on macOS with Apple Silicon processors. Ensure you are using version 26.0.1 or later.
- **pat-lost** (missed_deflection): I closed the window before copying my new PAT, can I view it again?
  - escalated as `model_escalated`, retrieval hit: True
- **copy-parquet-continue** (missed_deflection): Can I use ON_ERROR 'continue' when loading Parquet files with COPY INTO?
  - escalated as `model_escalated`, retrieval hit: True
- **vacuum-expire** (wrong_answer): How do I get rid of old Iceberg snapshots to save storage?
  - didn't cite the expected page
  - missing: expire snapshots
  - bot said: Use the `VACUUM TABLE` command to expire old snapshots and remove unreferenced files, thereby freeing up storage. This also controls your time travel window, as expired snapshots are no longer queryable.
- **s3-region** (missed_deflection): Our S3 bucket is in eu-west-1 but the Dremio Cloud project is in us-east-1. Will the S3 source work?
  - escalated as `model_escalated`, retrieval hit: True
