# Lossless snapshot storage — 3 December 2026

Retained snapshots now store their JSON/CSV artifacts as deterministic gzip files. The current JSON/CSV aliases under `data/` stay uncompressed, with identical contents, paths and hashes. This changes storage and transport; numerical data, formulas, field decisions and schema revision 1.3 stay unchanged.

The migration preserves the current build `20261203T032138Z-03cbd66a93df`. It does not recalculate prices, change observation dates, fetch source data or create another build. All three retained builds remain available, with the original output manifests kept byte-for-byte. Retention remains at least three builds plus every build younger than 24 hours.

## Reading snapshots

`current.json` now declares:

```json
"snapshot_transport": {
  "encoding": "gzip",
  "path_suffix": ".gz",
  "integrity": "Manifest bytes/sha256 describe the original decompressed JSON/CSV; output_manifest.json stays uncompressed"
}
```

The output manifest remains plain JSON. Its `path`, `bytes` and `sha256` continue to identify the original JSON/CSV artifact. For a snapshot artifact, append `.gz` to its logical URL, decompress it, then verify the original byte count and SHA-256 before parsing. For example:

```text
Current alias: data/datasets/cboe_vix.json
Snapshot:     data/snapshots/<build_id>/datasets/cboe_vix.json.gz
Manifest:     data/snapshots/<build_id>/output_manifest.json
```

Use the updated `asset_stats.client.SnapshotSession` or `examples/read_research.py`. The reader handles compressed snapshots, plain legacy snapshots and old pinned pointers that predate the transport declaration. Its old-pointer fallback requests only the gzip representation of the same build and artifact. It never substitutes the current build. Locally cached artifacts remain verified original bytes, so offline replay is unchanged.

Clients that manually construct historical snapshot URLs ending in `.json` or `.csv` need this transport rule or the updated reference reader. Framework scripts reading current `skill_inputs.json`, `statistics.json`, `macro_skill_inputs.json`, `macro.json` or current dataset aliases retain their existing URLs and payloads. No Framework skill files or token/output-selection rules were changed.

Decompression is bounded by the original manifest size, capped at 64 MB per artifact. Truncated gzip, invalid CRC, oversized expansion, a wrong original hash or an unsupported transport declaration fails explicitly. Binary gzip files have Git line-ending conversion disabled.

## Operations

Future statistics publications automatically pack snapshots. The site builder accepts both plain and packed source snapshots and copies packed bytes to the Pages package. It reports package size and refuses publication above a 900 MB budget, leaving room below the [official 1 GB Pages limit](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits).

To migrate an existing output without a statistics rebuild:

```powershell
py -3 -m asset_stats.storage --data-dir data --report reports/storage_report.json
py -3 -m asset_stats.site --require-snapshot
py -3 -m asset_stats.smoke --data-dir site/data
```

Compression is idempotent and leaves unknown/unmanaged files alone. Migration verifies every current alias and every retained artifact against its original hash. Git history is preserved; these measurements concern the current output tree and Pages package, rather than removal of old Git objects.

## Measurements and verification

The initial migration reduced the data output from **776,540,237 bytes to approximately 240.6 MB**. It preserved **216 current aliases**, **572 historical artifacts** and all three original manifests. The local Pages package decreased from **787,706,809 to 251,749,621 bytes**, **68.04% smaller**. The actual Linux Actions package measures **251,748,848 bytes**; the small difference is frontend line endings. [Full measurement and deployment evidence](evidence/snapshot-storage.json).

The public suite has **135 passing tests**, including nine storage-specific tests for exact original-byte preservation, unchanged retained builds, deterministic gzip, bounded expansion, corruption refusal, plain legacy reads, old-pointer fallback, offline replay and unknown-transport rejection. Real deployment verification checks each current plain alias and each corresponding compressed snapshot, decoding before validating its original manifest hash. Retained builds are additionally checked against their unchanged manifests.

The deployed [Actions run 47113228867](https://github.com/lvhanh270597/free_financial_data/actions/runs/47113228867) succeeded on verifier commit `c4a52140ea0e3caa4d20850c2d0027306b076569`. Its logs confirm 135 tests and the package size above. [All 435 current HTTP endpoints passed](evidence/snapshot-storage-deploy.json). A separate live check downloaded and verified [all 572 gzip artifacts and three original manifests](evidence/snapshot-storage-retained.json), totaling **30,910,058 compressed bytes** for **566,867,540 original bytes**. [29 live reader decisions and all 29 offline replays](evidence/snapshot-storage-reader.json) passed with 26 freshly downloaded gzip artifacts and no use of the earlier uncompressed cache.
