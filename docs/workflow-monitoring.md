# Workflow monitoring

`Monitor statistics workflows` runs hourly at minute 47 UTC and after `Update asset statistics` completes. GitHub schedules may be delayed. It checks default-branch scheduled/manual runs, verifies a pinned upstream completion receipt and macro observation ages using the existing `FINANCIAL_DATA_READ_TOKEN`, and requests a fresh rebuild only when upstream data is ready.

At most two automatic `Recovery #<run-id>` runs may start per Vietnam calendar day, with a 60-minute cooldown. Existing queued/running workflows prevent duplicates. Exhausted budgets, source blocks and workflows active over six hours are reported as failed monitor checks with a retained `workflow-watchdog-report` artifact and Actions summary. No quality limit is loosened to turn a failed build green.

The collector repository has its own monitor, using its own Actions token, to request explicit backfill before the downstream rebuild. Persistent blocked research datasets remain visible as coverage gaps rather than being retried without limit. The six Fed H.10 currencies now retain original publisher HTML provenance when FRED's distribution is delayed.
