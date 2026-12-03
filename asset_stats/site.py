"""Build a portable, dependency-free GitHub Pages dashboard from saved statistics."""
from __future__ import annotations

import argparse
import csv
import html
import json
import math
import re
from datetime import date, timedelta
from pathlib import Path
from statistics import fmean

from .build import ROOT, atomic_text, clean
from .sources import load_config, require
from .publication import copy_public_data, verify_current

PAGES = {"index": "Tổng quan", "gold": "Vàng", "statistics": "Thống kê", "correlations": "Tương quan", "macro": "Vĩ mô"}
PAGES['coverage']='Danh mục dữ liệu'


def correlation_data(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        for key in ("calendar_days", "pairs"):
            row[key] = int(row[key])
        for key in ("pearson_correlation", "beta_left_on_right"):
            row[key] = float(row[key]) if row[key] else None
    return rows


def diagonal_data(chart, correlations, as_of, minimum):
    ids = sorted({row[key] for row in correlations for key in ("left", "right")})
    output = []
    for size in sorted({row["calendar_days"] for row in correlations}):
        start = as_of - timedelta(days=size - 1)
        for pid in ids:
            points = chart["series"].get(pid, {}).get("points", [])
            returns = [current[1] / previous[1] - 1 for previous, current in zip(points, points[1:])
                       if previous[0] >= start.isoformat() and current[0] <= as_of.isoformat()
                       and previous[1] is not None and current[1] is not None and previous[1] > 0 and current[1] > 0]
            average = fmean(returns) if returns else None
            var = math.fsum((value - average) ** 2 for value in returns) if returns else 0
            output.append(dict(id=pid, calendar_days=size, pairs=len(returns),
                               value=1 if len(returns) >= minimum and var > 0 else None))
    return output


def build_site(data_dir, output_dir, web_dir, config_path, pipeline_status_override=None):
    data_dir, output_dir, web_dir = data_dir.resolve(), output_dir.resolve(), web_dir.resolve()
    require(output_dir != data_dir and not data_dir.is_relative_to(output_dir) and not output_dir.is_relative_to(data_dir),
            "Site output and statistics input directories must be separate")
    require(not web_dir.is_relative_to(output_dir) and not output_dir.is_relative_to(web_dir),
            "Site output and web source directories must be separate")
    stats = json.loads((data_dir / "statistics.json").read_text(encoding="utf-8"))
    chart = json.loads((data_dir / "chart_series.json").read_text(encoding="utf-8"))
    if (data_dir / "current.json").exists():
        pointer, _ = verify_current(data_dir)
        require(stats.get("build_id") == chart.get("build_id") == pointer["build_id"], "Dashboard inputs belong to different builds")
    require(stats["schema_version"] == chart["schema_version"] == 1, "Unsupported dashboard data schema")
    require(stats["as_of_date"] == chart["as_of_date"], "Statistics and chart series have different as-of dates; rebuild statistics")
    for pid in stats["assets"]:
        require(re.fullmatch(r"[a-z][a-z0-9_]*", pid), f"Unsafe asset id: {pid}")
    correlations = correlation_data(data_dir / "correlations.csv")
    cfg = load_config(config_path)
    report_path = data_dir.parent / "reports/build_report.json"
    pipeline_status = json.loads(report_path.read_text(encoding="utf-8")).get("status", stats["status"]) if report_path.exists() else stats["status"]
    if pipeline_status_override is not None:
        require(pipeline_status_override in ("ok", "incomplete", "error"), "Invalid pipeline status")
        pipeline_status = pipeline_status_override
    payload = dict(**stats, charts=chart, correlations=correlations,
                   pipeline_status=pipeline_status,
                   freshness_max_age_days=cfg["defaults"]["max_age_days"],
                   correlation_min_pairs=cfg["defaults"]["min_correlation_pairs"],
                   correlation_diagonal=diagonal_data(chart, correlations, date.fromisoformat(stats["as_of_date"]),
                                                       cfg["defaults"]["min_correlation_pairs"]))
    macro_path = data_dir / "macro.json"
    if macro_path.exists():
        macro = json.loads(macro_path.read_text(encoding="utf-8"))
        require(macro["schema_version"] == 1 and macro["as_of_date"] == stats["as_of_date"], "Macro and asset statistics have different as-of dates")
        require(macro.get("build_id") == stats.get("build_id"), "Macro and asset statistics belong to different builds")
        payload["macro"] = macro
    if (data_dir/'research.json').exists():
        payload['research']=json.loads((data_dir/'research.json').read_text(encoding='utf-8'))
        payload['research_catalog']=json.loads((data_dir/'catalog.json').read_text(encoding='utf-8'))
    presented=clean(payload)
    if 'research_catalog' in payload:presented['research_catalog']=payload['research_catalog']
    encoded = json.dumps(presented, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    for value, escaped in (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026"), ("\u2028", "\\u2028"), ("\u2029", "\\u2029")):
        encoded = encoded.replace(value, escaped)
    atomic_text(output_dir / "assets/data.js", "window.MARKET_DATA=" + encoded + ";\n")
    shell = (web_dir / "layout.html").read_text(encoding="utf-8")
    for page, title in PAGES.items():
        links = []
        for name, label in PAGES.items():
            active = " active" if name == page else ""
            aria = ' aria-current="page"' if name == page else ""
            icon = dict(index="◫", gold="◇", statistics="▥", correlations="▦", macro="◉",coverage="▤")[name]
            links.append(f'<a href="{name}.html" class="nav-link{active}"{aria}><span class="nav-icon" aria-hidden="true">'
                         f'{icon}</span>{html.escape(label)}</a>')
        nav = "\n".join(links)
        document = shell.replace("{{title}}", html.escape(title)).replace("{{page}}", page).replace("{{navigation}}", nav)
        document = document.replace("{{content}}", (web_dir / "pages" / f"{page}.html").read_text(encoding="utf-8"))
        atomic_text(output_dir / f"{page}.html", document)
    for asset in ("app.js", "styles.css"):
        atomic_text(output_dir / "assets" / asset, (web_dir / asset).read_text(encoding="utf-8"))
    atomic_text(output_dir / ".nojekyll", "")
    downloads = [data_dir / name for name in ("index.json", "statistics.json", "latest.csv", "rolling.csv", "correlations.csv", "skill_inputs.json")]
    downloads += [data_dir / "assets" / f"{pid}.json" for pid in stats["assets"]]
    downloads += [data_dir / name for name in ("macro.json", "macro_latest.csv", "macro_rolling.csv", "macro_skill_inputs.json") if (data_dir / name).exists()]
    for source in downloads:
        atomic_text(output_dir / "data" / source.relative_to(data_dir), source.read_text(encoding="utf-8"))
    if (data_dir / "current.json").exists():
        copy_public_data(data_dir, output_dir / "data")
    else:
        # Legacy fixtures/builds remain readable; production workflows require current.json.
        for filename in ("source_manifest.json", "chart_series.json"):
            if (data_dir / filename).exists():
                atomic_text(output_dir / "data" / filename, (data_dir / filename).read_text(encoding="utf-8"))
    package_bytes=sum(path.stat().st_size for path in output_dir.rglob('*') if path.is_file())
    require(package_bytes<=900_000_000,'Pages package exceeds the 900 MB publication budget; inspect storage before deploying')
    return dict(pages=len(PAGES), assets=len(stats["assets"]), status=stats["status"], as_of_date=stats["as_of_date"], output=str(output_dir),
        package_bytes=package_bytes,package_budget_bytes=900_000_000)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "site")
    parser.add_argument("--web-dir", type=Path, default=ROOT / "web")
    parser.add_argument("--config", type=Path, default=ROOT / "statistics_config.json")
    parser.add_argument("--pipeline-status", choices=("ok", "incomplete", "error"), help="Override the last pipeline result for an upstream workflow failure")
    parser.add_argument("--require-snapshot", action="store_true")
    args = parser.parse_args(argv)
    if args.require_snapshot:
        verify_current(args.data_dir)
    result = build_site(args.data_dir, args.output_dir, args.web_dir, args.config, args.pipeline_status)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
