"""Verify a packaged or publicly deployed snapshot, including every output hash."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen

from .publication import BUILD_ID, IDENTITY_FIELDS, safe_path, verify_current, verify_payload,decode_snapshot
from .sources import require


def download(url, expected):
    # Storage may migrate without a new numerical build. Revalidate its pointer
    # even when the same build ID was already checked on the previous deploy.
    target = url + ("&" if "?" in url else "?") + urlencode(dict(build=expected,verification=time.time_ns()))
    with urlopen(Request(target, headers={"User-Agent":"FinancialDataSnapshotVerifier/1.1", "Cache-Control":"no-cache"}), timeout=30) as response:
        require(response.status == 200, f"HTTP {response.status}: {url}")
        payload = response.read(64_000_001)
    require(len(payload) <= 64_000_000, f"Oversized endpoint: {url}")
    return payload


def wait_for_publication(base_url,expected_build,seconds):
    """Wait for the new pointer before downloading and hashing the whole site."""
    require(BUILD_ID.fullmatch(expected_build),'Invalid expected build')
    require(0<seconds<=600,'Publication wait must be 1..600 seconds')
    url=urljoin(base_url.rstrip('/')+'/', 'current.json')
    deadline=time.monotonic()+seconds
    while True:
        try:
            pointer=json.loads(download(url,expected_build))
            require(pointer.get('schema_version')==1 and pointer.get('build_id')==expected_build,'Pages still serves a different snapshot')
            return
        except Exception as error:last_error=str(error)
        remaining=deadline-time.monotonic()
        require(remaining>0,'Published snapshot did not become ready: '+last_error)
        print('Waiting for Pages publication: '+last_error,flush=True)
        time.sleep(min(10,remaining))


def verify_remote(base_url, expected_build):
    require(BUILD_ID.fullmatch(expected_build), "Invalid expected build")
    base_url = base_url.rstrip("/") + "/"
    pointer_url = urljoin(base_url, "current.json")
    pointer = json.loads(download(pointer_url, expected_build))
    require(pointer.get("schema_version") == 1 and pointer.get("build_id") == expected_build, f"Wrong current snapshot: {pointer_url}")
    manifest_path = f"snapshots/{expected_build}/output_manifest.json"
    require(pointer.get("manifest_path") == manifest_path, "Unsafe/mismatched manifest path")
    raw = download(urljoin(base_url, manifest_path), expected_build)
    require(len(raw) == pointer["manifest_bytes"] and hashlib.sha256(raw).hexdigest() == pointer["manifest_sha256"], "Remote pointer/manifest hash mismatch")
    manifest = json.loads(raw)
    require(manifest.get("schema_version") == 1 and manifest.get("build_id") == expected_build, "Remote manifest build/schema mismatch")
    require(manifest.get("manifest_kind") == "output_artifacts", "Wrong manifest kind")
    for key in IDENTITY_FIELDS:
        require(manifest.get(key) == pointer.get(key), f"Remote pointer/manifest metadata mismatch: {key}")
    transport=pointer.get('snapshot_transport')
    if transport is not None:require(isinstance(transport,dict) and transport.get('encoding')=='gzip' and transport.get('path_suffix')=='.gz','Unsupported remote snapshot transport')
    seen = set()
    jobs = []
    for entry in manifest["files"]:
        path = entry["path"]
        safe_path(Path("manifest-path-validation"), path)
        require(path not in seen, "Duplicate remote manifest path")
        seen.add(path)
        jobs.extend([(urljoin(base_url, path), entry,False), (urljoin(base_url, f"snapshots/{expected_build}/{path}"+('.gz' if transport else '')), entry,bool(transport))])
    require({"skill_inputs.json", "statistics.json", "source_manifest.json", "chart_series.json", "history/index.json"} <= seen,
            "Missing required public endpoints")
    if "macro.json" in seen:
        require("macro_skill_inputs.json" in seen, "Macro skill inputs missing")
    failures = []

    def check(url, entry,packed):
        payload=download(url, expected_build)
        verify_payload(decode_snapshot(payload,entry) if packed else payload, entry, expected_build, manifest)
        return url

    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {pool.submit(check, url, entry,packed): url for url, entry,packed in jobs}
        for future in as_completed(futures):
            try:
                future.result()
            except Exception as exc:
                failures.append(dict(endpoint=futures[future], error=str(exc)))
    # Manifest alias is separately pinned because it cannot hash itself.
    try:
        require(download(urljoin(base_url, "output_manifest.json"), expected_build) == raw, "Manifest alias differs from pinned manifest")
    except Exception as exc:
        failures.append(dict(endpoint=urljoin(base_url, "output_manifest.json"), error=str(exc)))
    require(not failures, json.dumps(failures, ensure_ascii=False))
    return dict(status="ok", build_id=expected_build, endpoints_checked=len(jobs) + 3, files=len(seen), base_url=base_url)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--base-url")
    parser.add_argument("--expected-build")
    parser.add_argument("--attempts", type=int, default=1)
    parser.add_argument('--publication-wait-seconds',type=int,default=0)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--github-output", action="store_true")
    args = parser.parse_args(argv)
    require(1 <= args.attempts <= 6, "Attempts must be 1..6")
    require(0<=args.publication_wait_seconds<=600,'Publication wait must be 0..600 seconds')
    require(not args.publication_wait_seconds or args.base_url,'Publication wait requires --base-url')
    failures = []
    report = None
    for attempt in range(args.attempts):
        try:
            if args.base_url:
                if attempt==0 and args.publication_wait_seconds:
                    wait_for_publication(args.base_url,args.expected_build,args.publication_wait_seconds)
                report = verify_remote(args.base_url, args.expected_build)
            else:
                require(args.data_dir is not None, "Require --data-dir or --base-url")
                pointer, manifest = verify_current(args.data_dir)
                require(args.expected_build is None or pointer["build_id"] == args.expected_build, "Unexpected local build")
                report = dict(status="ok", build_id=pointer["build_id"], files=len(manifest["files"]))
            break
        except Exception as exc:
            failures.append(str(exc))
            print(f"Snapshot verification attempt {attempt + 1}: {exc}", flush=True)
            if attempt + 1 < args.attempts:
                time.sleep(10)
    report = report or dict(status="error", build_id=args.expected_build, errors=failures)
    if args.report:
        from .build import atomic_text, json_text
        atomic_text(args.report, json_text(report))
    if args.github_output and report["status"] == "ok":
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            output.write(f"build_id={report['build_id']}\n")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
