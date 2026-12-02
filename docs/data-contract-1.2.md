# Data contract 1.2 — current use, sampling and source evidence

Schema version remains `1`; revision and formula version become `1.2`. The snapshot protocol from [1.1](data-contract.md) still applies. One assessment must pin one `current.json`, verify its output manifest, and use only URLs under that build. SHA-256 and byte counts apply to original downloaded bytes, before decoding. They establish file consistency; benchmark and economic correctness require separate checks.

## Consumer migration

| Previous field/behavior | Revision 1.2 | Consumer action |
|---|---|---|
| `latest` is last non-null price | Preserved for compatibility; may be historical or excluded | Use `latest_source_observation` for the current source row |
| One latest price | Adds `latest_quoted_observation`, `latest_usable`, `retained_previous_observation` | Keep dates and eligibility with each value |
| Skill `price` could be read independently of quality | Null unless the default daily-context policy approves the newest source row | Read `raw_latest_value` for inspection; use `approved_value` from the policy helper for decisions |
| `quality.usability.daily_price` describes input validity | Current-use approval; raw validity is `input_eligibility.daily_price` | Re-evaluate at assessment time; generated booleans do not refresh themselves |
| OHLC eligibility implied ATR availability | `ohlc_input_eligible`, `atr14_available`, `indicator_availability` and policy readiness are separate | Check warm-up, sample count, sampling and freshness |
| Daily annualized risk follows declared 252/365 frequency | Suppressed when sampling cannot support daily/session interpretation | Use labeled observed-interval changes or supply a verified session calendar |
| Macro `latest` is last computable period | Preserved; `target_period`/`target_value` describe the actual current target, including null | Never substitute `last_computable` for a missing target |
| Source status meant most recent success | Separate last attempt, successful fetch, observation age and fetch age | Combine them through a versioned readiness policy |
| Three retained builds | At least three plus every build younger than 24 hours | Cache assessment artifacts; handle explicit expiration |

Price `quality.scope=latest_source_observation` and `observation_date` always refer to the final source row, even when it is null or rejected. Quoted/usable retained objects carry their actual dates. History preserves missing rows. An all-null series remains an explicitly unavailable series rather than disappearing.

`latest_usable` means a historical input eligible for statistics; it does not mean fresh enough for a current decision. A community SJC daily quote requires explicit daily-policy acceptance and does not qualify as an intraday quote or OHLC.

## Macro periods and dependencies

Current targets use source periods, including null records. Same-frequency transforms use the relevant raw period anchors. Weekly net liquidity uses weekly WALCL/WDTGAL periods, with daily RRP aligned to that exact day; a later daily RRP does not advance the weekly target. Synthetic FX requires same-day components and retains its synthetic identity. Component periods, missing current/lag dependencies and their roles remain inspectable.

Missing dependencies distinguish null source values, absent periods, insufficient imported history, non-positive denominators and formerly seen periods omitted by a later response. CPI October 2025 has the explicit `publisher_data_unavailable_shutdown_2025` explanation linked to [BLS](https://www.bls.gov/cpi/additional-resources/2025-federal-government-shutdown-impact-cpi-faq.htm). No interpolation fills it. Insufficient samples and missing dependencies are distinct from formula/source errors.

`macro_latest.csv` retains legacy `date`/`value` for the last computable observation and adds `target_period`, `target_value`, `ready_for_use`. Use the target columns for current inputs. The dashboard displays the current source/target period and labels any retained historical result separately.

## Sampling and indicator availability

Every historical return pair exposes its gap and sampling eligibility. Crypto's declared daily 24/7 calendar detects missing days; a seven-day change is not a daily return. Missing/rejected rows are not bridged or filled. Unknown market calendars keep `missing_expected_sessions=null` rather than claiming zero. A verified `explicit_sessions` calendar can certify weekend/holiday gaps within its stated coverage; production exchange holiday calendars are not yet supplied.

Observed-interval return distributions and historical tails remain available with their sampling labels. Daily annualized volatility requires sufficient eligible daily/session pairs and no rejected endpoints in the window; otherwise it is null. Native-row technical values can exist without verified daily/session coverage. Numerical availability does not certify that coverage.

EMA/SMA, RSI, MACD, Bollinger, ATR, volatility and tails include availability information: value/status, required/available samples, scope/date and reason codes. Known expected missing days reset state without inserting rows. ATR requires its own contiguous warm-up after invalid OHLC. Independently detected OHLC errors produce field-specific issues even when the source did not flag them. Provider volume units remain unverified where undocumented.

## Versioned readiness and reference reader

`asset_stats.readiness.evaluate` returns `ready_for_use`, `approved_value`, policy ID/config/hash, assessment time, observation date and structured refusals. Default `daily_context/1` requires a successful latest attempt and a successful source fetch within three days, valid current input, observation age within its asset/native-frequency guard, valid components and accepted source policy. Unknown quality flags that affect the value require review. Unknown quote time never becomes a fabricated timestamp.

Optional policy fields include `max_source_age_days`, `max_observation_age_days`, `allow_daily_community`, `require_closed_bar`, and `expected_symbol`, `expected_instrument_type`, `expected_currency`, `expected_unit`, `expected_code`, `expected_source_type`, `expected_frequency`, `expected_source_timezone`. Purposes are `daily_price`, `atr14`, `intraday_quote`, or `macro_level` through the macro helper. This daily dataset does not certify intraday execution or historical point-in-time availability.

```python
from asset_stats.client import SnapshotSession

session = SnapshotSession(cache_dir="assessment-cache")
session.get("source_manifest.json")
item, decision = session.price("bitcoin", policy={
    "id": "btc-daily-context/1", "expected_symbol": "BTC-USD",
    "expected_currency": "USD", "expected_unit": "BTC",
    "expected_source_timezone": "UTC",
})
value = decision["approved_value"]  # None on any refusal
macro, macro_decision = session.macro("DFII10")
```

Confirm the configured asset unit before setting an expected-unit policy; a mismatch deliberately refuses use. For SJC daily context, explicitly set `id` and `allow_daily_community=True`; this does not approve an intraday purpose or confirmed closed-bar request.

The session pins once and can be shared by collectors (document reads use a lock). It verifies manifest role, identity, sizes/hashes and applicable schemas. Network retries are bounded on the same URL/build. An unavailable artifact raises `ArtifactUnavailable`; independent verified artifacts stay accessible. A pruned snapshot raises `SnapshotExpired`; explicitly call `restart()` and restart the entire assessment, rather than mixing partial results. Cache stores original manifest/pointer/artifact bytes by build. `SnapshotSession.from_archive(path)` supports offline replay and re-verifies bytes; replay does not make old inputs fresh.

Run `py -3 examples/read_snapshot.py --cache-dir assessment-cache --asset bitcoin --macro DFII10`. The tested reference implementation and fixtures are delivered here. Frameworks source, installed skills and ZIP bundles have not been migrated by this build.

## Source evidence and observation tracking

Yahoo chart raw payloads are archived in the source repo and linked to per-date metadata. Bitcoin and WTI, and other successfully refreshed Yahoo products, carry the provider epoch, UTC timestamp, IANA timezone, timestamp kind and date-label method through source CSV metadata, history, stats and skill feeds. `source_evidence/<asset>.json` publishes an original UTF-8 payload envelope and its original-byte SHA-256 for the latest captured payload. Earlier observation payload references remain in source metadata/Git; the public envelope is not a complete archive of all earlier responses.

Provider symbol, currency, instrument type and timestamp membership are checked against archived bytes. A provider exchange code is not a verified execution venue. Chart timestamp meaning remains `boundary_semantics_unverified`; `bar_start_utc`, `bar_end_utc`, `is_closed`, exact futures contracts, expiry, roll/adjustment and historical exchange calendars stay null/unverified without evidence. Current trading-session metadata is not proof of historical bar closure. No midnight-plus-24-hours convention is promoted to a confirmed close.

The official BEA release header provides an evidenced period release time for PCE/PCE core and an explicitly scheduled next event, with America/New_York/DST validation. It is not proof of when a later revision became available. Other undocumented release times, vintages and FX fixing times remain unknown. A scheduled event is not a confirmed future release.

FRED macro tracking starts with this implementation. `macro_observation_log.json` exports first-seen/value-first-seen records, import/tracking times, old/new revisions, detection times, source URLs and payload hashes. Historical rows imported as a baseline have unknown earlier first-seen; initial import time is separate. A new period observed after tracking began receives the actual retrieval time. Revision type is unverified unless the publisher supplies evidence. These records do not reconstruct vintages before tracking started.

## Validation, health and retention

State-aware validators check pointer/manifest, price, macro, history, source roles, required fields, numeric/nullability, date/timezone and key status enums. Cross-file invariants cover final history values/dates, quality flags, benchmark identity and rolling counts. Failure fixtures cover pointer rotation, pruning, missing artifacts, transient endpoint errors, corrupt hashes, source failures and independent partial publication.

`health.json` describes the prepared snapshot's source attempts/success ages, readiness and missing targets. Actual publication and post-deploy HTTP/hash verification run later; their authoritative outcome is the Pages workflow and `pages-endpoint-verification/deploy_smoke.json` artifact, not a success flag written into the immutable snapshot before deployment.

`source_comparison.json` publishes selected BLS CPI, Fed H.15 nominal/real-yield and BEA PCE comparisons, original publisher responses, exact definitions, periods and rounding tolerances. It checks whether warehouse input hashes still match the audit. Fourteen matched samples do not certify every asset or all economic definitions. Publisher differences should be reported, not overwritten to force agreement.

At least three snapshots plus every snapshot younger than 24 hours remain at direct Pages URLs. After pruning, use an assessment's verified local cache or Git history at the recorded build/producer and data commits. Direct snapshot URLs are not promised forever. Generated timestamps do not refresh upstream source evidence.

Specialized COT, ETF flows/holdings/AUM, inventories, costs, expanded crypto fundamentals, Vietnam filings and a general event-calendar adapter remain future work with separate source/benchmark/unit verification. The current release does not claim these datasets.
