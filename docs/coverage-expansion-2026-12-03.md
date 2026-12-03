# Source coverage expansion — 3 December 2026

This continues the complete handoff after the original 115-adapter acceptance. The collector now configures **151 specialist datasets**, an increase of 36, while preserving the original 16 price/statistics series and 61 macro indicators. Existing specialist IDs remain available; document-only entries point to related typed datasets where a usable subset was obtained. Related datasets are discovery links, not automatic economic substitutes.

Implementation status, source access, business coverage and per-field consumer readiness remain separate. An adapter that parses a forecast correctly can be implemented while its fields still require explicit forecast acceptance. The generated [catalog](https://lvhanh270597.github.io/free_financial_data/data/catalog.json), [blocker table](https://lvhanh270597.github.io/free_financial_data/data/blocked_sources.json) and [models](https://lvhanh270597.github.io/free_financial_data/data/models.json) describe the actual pinned run.

## Added usable source coverage

| Area | Collected and checked | Definition and limits |
|---|---|---|
| US policy | Native FOMC implementation: target bounds, IORB, standing repo, ON RRP and primary credit; decision/effective dates; statement release clock checked against New York DST | A target/administered parameter is separate from an observed traded rate. No inferred intraday release clock |
| ECB | Effective-date rate history and latest native monetary decision, including unchanged decisions | Deposit, MRO and marginal lending remain separate; retired variable tenders are missing, not zero. Actual timezone is Europe/Berlin |
| Japan | Latest native BoJ Statement on Monetary Policy, overnight call target and its “around” qualifier | Announcement date does not invent a rate-change effective date or observed call transactions |
| China | Latest native PBOC open-market operation table, actual tenor, rate, bidding and awarded RMB amounts | The retrieved release has an overnight operation. It does not fill a missing 7-day rate or LPR |
| CME | Gold/silver/copper inventory file aliases; official energy bulletin settlements and OI for WTI and Henry Hub gas | Native FINAL/PRELIMINARY and trade date retained. Selected delivery months are one/six calendar months after trade date, explicitly not verified M1/M6 expiry ranks. Quote/trading units are checked against separate physical rulebooks |
| Dated WTI bars | Individually named January/June 2027 NYMEX contracts with provider identity, USD and native barrel evidence | Provider daily bars remain distinct from official settlements. Current provider-day bars require preliminary acceptance |
| IBIT | Actual issuer product-data API, BTC row quantity and explicit definition of quantity as bitcoins; separately dated NAV/shares | Holdings are not flows; NAV and holdings market value may have different timing. USD cash is not mistaken for BTC |
| USGS | Copper/silver country production, native units and editions; copper refinery production where unambiguous | Thousand metric tonnes and tonnes are distinct. Estimated rows/cells retain preliminary gates. Ambiguous reserve footnotes and dashes are not invented values |
| Metals | Public Silver Institute mine/recycle/industrial/total-demand facts; ICSG preliminary copper YTD changes and balance; Cochilco Chile C1 mine costs | ICSG YTD is not an individual month; Chile C1 is not global AISC. Country/sample/period and by-product credit scope remain explicit |
| Investment | IEA World Energy Investment 2026 upstream oil/gas and separately named energy totals, including full original PDF | Forecast/estimate, real 2025 USD and the report's currency methodology are retained; not nominal actual capex |
| PMI | Verified public S&P US manufacturing October 2026 release | One native release, not a claim of the newest global manufacturing/services feed |
| Exchange derivatives | Official Binance monthly funding archives and delayed daily 5-minute OI archives for BTC/ETH | Funding carries its actual event interval. OI quote value is USDT. One/two-day archive fallback is explicit and not a live quote; live adapters retain their own results and regional access failures |
| Bitcoin valuation inputs | Nine native Bitview/Bitcoin Research Kit series: price, market/realized cap, realized price, MVRV and LTH/STH supply/realized prices; actual date vector and metadata verified | CC BY 4.0 attribution. All-UTXO provider namespace, **150-day** boundary, not a 155-day Glassnode/Coin Metrics equivalent. Current UTC-day data stays preliminary until retrieved again as a completed period |
| HPG prices | Independently corroborated raw OHLC scale on ten recent completed dates; normalized VND OHLC | Historical mismatches are flagged and refused individually. Current Vietnam-day bars stay preliminary and are excluded from asynchronous cross-provider mismatch checks. Adjusted-price methodology remains unverified |
| HPG issuer reports | Exact-original-bound reviewed quarter/annual facts, shares/par/equity/NCI, VAS declaration, YTD/current and exact prior comparative periods | Reviewed issuer/period scope. New or changed latest filings block default current use until mapped. Audit opinion and complete notes are not inferred |
| HPG annual OCR | Automatic latest native annual-income discovery and OCR of the reviewed page layout, current/prior columns, native line codes, confidence and exact profit allocation | No letter-to-digit repair or missing-cell zero. Low-confidence/ambiguous fields stay unavailable; missing current amounts cannot shift prior-year values into the current year |
| HPG corporate actions | VSDC issuer/ISIN, cash dividend, record/payment dates, stock-dividend ratio/rounding and registered share count | Registered shares are not free float; record date is not an inferred ex-date. Latest related notices are selected by actual native update time |

## Derived calculations and readers

`model:btc_bitview_realized_metrics` recomputes same-period MVRV, validates native MVRV and realized-price identities, exposes the native 150-day cohort shares and calculates a separately named population-history Z variant. Its denominator requires at least 365 contiguous positive priced days through the selected complete UTC day. Gaps, invalid fields or provisional rows refuse Z without silently changing its history. It does not claim Glassnode MVRV-Z equivalence or an investment recommendation.

`model:hpg_native_annual_ytd_bridge` calculates consolidated revenue/profit, parent profit and CFO as FY2025 + nine months 2026 − comparative nine months 2025. Every input carries its decision, period and VND unit. This is a reported-basis scenario: annual/interim accounting-form regimes differ and restatement reconciliation remains pending. Native annual revenue minus comparative YTD differs by VND 504 million from the broker's Q4 revenue; the cause is unestablished and no value is repaired to force agreement. Parent profit and consolidated profit are separate; no current-share proxy is presented as reported EPS.

Consumer policy `research_field/3` uses the native source timezone for date-only observations and the actual instant for intraday observations. A future effective date cannot become active merely because UTC has moved to the next day. Per-field estimated flags and latest-filing supersession are checked. Readers can explicitly accept preliminary data or request an exact historical period; time passing alone does not finalize a previously fetched provisional value. Old immutable snapshots remain readable with their recorded build decisions, while consumer decisions are reevaluated by the current reader.

Source originals retain their URL, hash, byte count and source coordinate. Large PDFs are reconstructed losslessly from verified bounded parts. OCR is separate derived evidence, pinned to original PDF/page, renderer/engine versions and packaged model hashes; both internal integrity and external artifact hash are checked. PDFium access is serialized because its process-global state is not thread safe. Tracking distinguishes unchanged-common-value schema enrichment and identical-original normalization changes from an observed source value change whose publisher cause remains unknown.

## Remaining actual limits

The authoritative current detail is the single generated blocker table. These are examples of limits that added scripts cannot honestly erase:

- LME cash/3-month prices and warrant/location stocks still need an accessible source with matching definitions and publication rights. COMEX inventory is a separate benchmark.
- Native GLD workbook and Metals Focus silver-cost report restrict redistribution. Their numeric facts remain private; public exports contain restriction metadata and withhold values. An accessible PDF does not remove its terms.
- CME contract expiry/session calendars and FedWatch probabilities are separate from the retrieved bulletin and physical rulebooks. No verified M1/M6 rank, complete session calendar or probability distribution is inferred.
- Current full S&P PMI country/services coverage, ICE MOVE observations, detailed OPEC actual production/capacity/spare capacity, complete WGC sector breakdowns, altcoin vesting/economic-rights/deployed-security evidence and complete issuer notes still have source, mapping or evidence gaps. A public OPEC statement with no new numeric quotas does not establish those quantities.
- AAVE/other protocol documents and roadmap text do not prove deployed post-quantum security. Token identity or repository releases do not establish vesting rights or activated cryptography.
- HPG is a configured issuer sample; reviewed facts and one native OCR layout do not establish universal Vietnamese company coverage or verified restated TTM.

## Daily operation

Both repositories now use **08:15 and 23:15 Asia/Saigon** (`01:15` and `16:15` UTC). The late slot is after CME's usual 10:00 Chicago final-bulletin publication in both DST seasons. Matching source receipts include the exact cron, Vietnam date and slot, so the former 19:15 receipt cannot satisfy the new late slot. Public statistics wait at most 50 minutes; the specialist collector has a bounded 15-minute component budget. No additional secret is required.

The original 1.3 report records the December 2 acceptance and its 115-adapter counts. New validation and deployment receipts for this expansion are recorded below once their real runs finish; configured schedules do not prove a future cron execution.

## Validation receipts

Local verification: 31 specialist tests, 33 gold tests, 28 market tests, 7 macro tests and 126 public tests passed (225 total). This includes actual archived source replay, parser failures, OCR geometry/confidence/integrity, native intraday-bar handling, timezone/effective-date gates, exact receipt cron, historical gaps, source-specific model identities and TTM period refusal. Deployment evidence is added after the clean commits and real Actions runs complete.
