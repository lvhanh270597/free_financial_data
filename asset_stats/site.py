"""Build a portable, dependency-free GitHub Pages dashboard from saved statistics."""
from __future__ import annotations

import argparse
import csv
import html
import json
import math
import re
import hashlib
from datetime import date, timedelta
from pathlib import Path
from statistics import fmean

from .build import ROOT, atomic_text, clean
from .sources import load_config, require
from .publication import copy_public_data, verify_current
from .site_views import SiteViews,load_markets

PAGES = {"index": "Tổng quan", "gold": "Vàng", "statistics": "Thống kê", "correlations": "Tương quan", "macro": "Vĩ mô"}
PAGES['coverage']='Danh mục dữ liệu'
PAGES['binance-beta']='Beta Binance Spot'


def javascript_json(value):
    encoded=json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(',',':'))
    for value,escaped in (('<','\\u003c'),('>','\\u003e'),('&','\\u0026'),('\u2028','\\u2028'),('\u2029','\\u2029')):encoded=encoded.replace(value,escaped)
    return encoded


def script_payload(path,value):
    atomic_text(path,'window.MARKET_DATA='+javascript_json(value)+';\n')


def beta_history_payload(output, history_path):
    if not history_path.is_file():
        return None
    history = json.loads(history_path.read_bytes())
    shards = [{} for _ in range(16)]
    for asset_id, asset in history.pop("assets").items():
        index = sum(map(ord, asset_id)) % len(shards)
        shards[index][asset_id] = asset
    parts = []
    for index, assets in enumerate(shards):
        payload = json.dumps(dict(history, assets=assets), ensure_ascii=False, allow_nan=False,
                             separators=(",", ":")) + "\n"
        path = f"assets/payloads/beta-history-{index}.json"
        atomic_text(output / path, payload)
        parts.append(dict(path=path, sha256=hashlib.sha256((output / path).read_bytes()).hexdigest()))
    return dict(path="data/binance_beta/beta_history.json", parts=parts)


def navigation(page,markets):
    groups=[('',[('index','Tổng quan','◫')]),
        ('Thị trường',[(m['page'],m['label'],m['icon']) for m in markets]),
        ('Phân tích',[('macro','Vĩ mô','◉'),('statistics','Thống kê & so sánh','▥'),('correlations','Tương quan','▦'),('binance-beta','Beta Binance Spot','β')]),
        ('Dữ liệu',[('coverage','Nguồn & độ phủ','▤'),('updates','Trạng thái cập nhật','◷'),('downloads','Tải dữ liệu / API','↓')])]
    result=[]
    for label,links in groups:
        result.append('<section class="nav-group">'+(f'<h2 class="nav-group-title">{html.escape(label)}</h2>' if label else ''))
        for route,title,icon in links:
            active=route==page
            result.append(f'<a href="{route}.html" data-route="{route}" class="nav-link'+(' active' if active else '')+'"'+(' aria-current="page"' if active else '')+f'><span class="nav-icon" aria-hidden="true">{icon}</span>{html.escape(title)}</a>')
        result.append('</section>')
    return '\n'.join(result)


def write_page_payloads(output,stats,chart,macro,catalog,research,cfg,views,pipeline_status,correlations,minimum):
    frame={key:value for key,value in stats.items() if key not in ('assets','inputs','conventions','comparison','errors')}
    frame.update(assets={},pipeline_status=pipeline_status,freshness_max_age_days=cfg['defaults']['max_age_days'],
        asset_index=list(views.index.values()),market_index=[{k:m[k] for k in ('id','page','label','scope','description','primary_assets')} for m in views.cfg['markets']])
    routes={};sizes={}
    series_files={}
    for pid in views.index:
        series=chart.get('series',{}).get(pid)
        if pid=='hpg':series=dict(points=views.hpg(full=True)['points'])
        if not series:series=dict(points=[])
        path=output/'assets/payloads'/f'series-{pid}.js'
        body='window.MARKET_DATA.charts ||= {}; window.MARKET_DATA.charts.series ||= {};\n'
        body+='window.MARKET_DATA.charts.series['+json.dumps(pid)+']='+javascript_json(series)+';\n'
        body+='window.ATLAS_CHUNK_BUILDS ||= {}; window.ATLAS_CHUNK_BUILDS['+json.dumps(pid)+']='+json.dumps(stats.get('build_id','legacy'))+';\n'
        atomic_text(path,body);digest=hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        series_files[pid]=f'assets/payloads/series-{pid}.js?v={digest}';sizes['series-'+pid]=path.stat().st_size
    def write(name,payload,scripts,series=()):
        path=output/'assets/payloads'/f'{name}.js';script_payload(path,dict(frame,**payload))
        sizes[name]=path.stat().st_size
        digest=hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        routes[name]=dict(payloads=[f'assets/payloads/{name}.js?v={digest}']+[series_files[pid] for pid in series if pid in series_files],scripts=scripts)
    def brief(pid):
        view=views.asset(pid);view.pop('points',None);return view
    summaries=[dict(m,asset_views=[brief(pid) for pid in m['primary_assets'] if pid in views.index]) for m in views.cfg['markets']]
    write('index',dict(market_summaries=summaries[:3],watchlist=[brief(pid) for pid in views.cfg['watchlist'] if pid in views.index],
        context_cards=[views.macro_card(d['id'],d['label']) for d in views.cfg['context']]),['overview.js'])
    for definition in views.cfg['markets']:
        market=views.market(definition)
        for view in market['asset_views']:view.pop('points',None)
        payload=dict(market=market,drivers=views.drivers(definition),charts=dict(series={}))
        if definition['id']=='gold':
            ids=definition['assets']
            assets={}
            for pid in ids:
                if pid not in stats['assets']:continue
                s=stats['assets'][pid]
                assets[pid]={k:s[k] for k in ('asset','status','latest_source_observation','historical_periods') if k in s}
                assets[pid]['calendar_windows']={'365':{'price':s.get('calendar_windows',{}).get('365',{}).get('price')}}
            payload.update(assets=assets,
                quote_views={pid:views.asset(pid)['quote'] for pid in ids if pid in views.index},
                charts=dict(series={},gold_comparison=chart.get('gold_comparison',{})))
        write(definition['page'],payload,['gold.js'] if definition['id']=='gold' else ['markets.js'],definition['assets'])
    write('statistics',dict(assets=stats['assets'],charts=dict(series={})),['statistics.js'],stats['assets'])
    write('correlations',dict(assets={pid:{k:s[k] for k in ('asset','status','latest_source_observation') if k in s} for pid,s in stats['assets'].items()},charts=dict(series={}),correlations=correlations,correlation_min_pairs=minimum,
        correlation_diagonal=diagonal_data(chart,correlations,date.fromisoformat(stats['as_of_date']),minimum)),['correlations.js'],sorted({r[k] for r in correlations for k in ('left','right')}))
    write('macro',dict(macro=macro,research_policy_cards=[views.research(pid,field,label) for pid,field,label in [
        ('fed_fomc_implementation','target_upper_percent','Fed · cận trên mục tiêu'),
        ('ecb_native_monetary_decision','deposit_facility_percent','ECB · lãi suất tiền gửi'),
        ('boj_native_overnight_target','uncollateralized_overnight_call_rate_target_percent','BoJ · mục tiêu overnight'),
        ('pboc_native_repo_operations','repo_overnight_rate_percent','PBOC · reverse repo overnight')]]),['macro.js'])
    write('coverage',dict(research=research,research_catalog=catalog),['coverage.js'])
    beta = views.read('binance_beta/beta_latest.json', {})
    beta_history = beta_history_payload(output, views.data / 'binance_beta/beta_history.json')
    write('binance-beta', dict(binance_beta=beta, binance_beta_history=beta_history), ['binance-beta.js'])
    receipt=views.read('pipeline_receipt.json',{});health=views.read('health.json',{})
    write('updates',dict(operations=dict(receipt={k:receipt[k] for k in ('status','finished_at') if k in receipt},health={'summary':health.get('summary',{})},vietnam=health.get('vietnam'),
        catalog_count=catalog.get('count',0),specialist_count=catalog.get('specialist_count',0),
        source_issues=[dict(id=r['id'],name=r['name'],status=r.get('source_fetch',{}).get('last_attempt_status'),at=r.get('source_fetch',{}).get('last_attempt_at'))
            for r in catalog.get('datasets',[]) if r.get('source_fetch',{}).get('last_attempt_status')=='error'])),['operations.js'])
    write('downloads',dict(downloads=[dict(label=label,path=path,description=description) for label,path,description in [
        ('Giá và đầu vào cho skill','skill_inputs.json','Giá được duyệt, kỳ quan sát và trạng thái từng tài sản.'),
        ('Đầu vào vĩ mô','macro_skill_inputs.json','Giữ đúng kỳ và ngưỡng độ mới của từng chỉ tiêu.'),
        ('Thống kê tài sản','statistics.json','Các cửa sổ, chỉ báo, mô tả rủi ro và nguồn.'),
        ('Danh mục dữ liệu','catalog.json','Toàn bộ định nghĩa, phạm vi và nguồn dữ liệu.'),
        ('Cổ phiếu & chỉ số Việt Nam','vietnam/index.json','Danh sách toàn thị trường, giá phiên hoàn tất và đường dẫn thống kê từng mã.'),
        ('Mô hình tự tính','models.json','Namespace, giả định và giới hạn của từng phép tính.'),
        ('Bảng giá CSV','latest.csv','Giá quan sát gần nhất và các cờ chất lượng.'),
        ('Ma trận tương quan CSV','correlations.csv','Các cặp return thực sự trùng kỳ.'),
        ('Ghim phiên dữ liệu','current.json','Manifest và hash; reader kiểm tra cùng một snapshot.')]]),['operations.js'])
    asset_routes={}
    for pid in views.index:
        detail=views.asset_detail(pid);detail.pop('points',None)
        name='asset-'+pid;write(name,dict(asset_view=detail,charts=dict(series={})),['asset.js'],[pid])
        asset_routes[pid]=routes.pop(name)
    write('stock-asset',dict(stock_drivers_hpg=views.drivers(next(m for m in views.cfg['markets'] if m['id']=='vietnam'))),['asset.js'])
    stock_route=routes.pop('stock-asset')
    routes['asset']=dict(payloads=[],scripts=['asset.js'],vietnam=stock_route)
    # Only remove obsolete generated payloads; public aliases/snapshots are unrelated.
    expected={name+'.js' for name in sizes}
    owned=r'(?:series-[a-z][a-z0-9_]*|asset-[a-z][a-z0-9_]*|stock-asset|index|gold|crypto|vietnam|commodities|statistics|correlations|macro|coverage|updates|downloads|binance-beta)\.js'
    for path in (output/'assets/payloads').glob('*.js'):
        if re.fullmatch(owned,path.name) and path.name not in expected:path.unlink()
    return routes,asset_routes,sizes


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
    macro_path=data_dir/'macro.json'
    macro=json.loads(macro_path.read_text(encoding='utf-8')) if macro_path.exists() else None
    if macro:
        require(macro['schema_version']==1 and macro['as_of_date']==stats['as_of_date'],'Macro and asset statistics have different as-of dates')
        require(macro.get('build_id')==stats.get('build_id'),'Macro and asset statistics belong to different builds')
    market_cfg=load_markets(web_dir/'markets.json')
    views=SiteViews(data_dir,stats,chart,macro,market_cfg)
    catalog=views.read('catalog.json',dict(datasets=[],count=0,specialist_count=0))
    research=views.read('research.json',dict(datasets=[]))
    routes,asset_routes,payload_sizes=write_page_payloads(output_dir,stats,chart,macro,catalog,research,cfg,views,pipeline_status,correlations,cfg['defaults']['min_correlation_pairs'])
    ui_hash=hashlib.sha256()
    for path in sorted(web_dir.rglob('*')):
        if path.is_file():ui_hash.update(path.relative_to(web_dir).as_posix().encode()+path.read_bytes())
    ui_version=ui_hash.hexdigest()[:16]
    route_data=dict(build_id=stats.get('build_id','legacy'),ui_version=ui_version,pages=routes,assets=asset_routes)
    vn_index=data_dir/'vietnam/index.json'
    if vn_index.exists():
        raw=vn_index.read_bytes()
        route_data['vietnam']=dict(path='vietnam/index.json',sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw))
        routes['vietnam']['scripts']=['vietnam.js']
    encoded=json.dumps(route_data,ensure_ascii=False,separators=(',',':'))
    atomic_text(output_dir/'assets/routes.js','window.ATLAS_ROUTES='+encoded+';\n')
    route_version=hashlib.sha256((output_dir/'assets/routes.js').read_bytes()).hexdigest()[:16]
    pages=dict(PAGES)
    pages.update({m['page']:m['label'] for m in market_cfg['markets']})
    pages.update(dict(asset='Tài sản',updates='Trạng thái cập nhật',downloads='Tải dữ liệu / API'))
    shell=(web_dir/'layout.html').read_text(encoding='utf-8')
    for page,title in pages.items():
        template='market' if page in {m['page'] for m in market_cfg['markets']} and page!='gold' else page
        if page=='vietnam' and vn_index.exists():template='vietnam'
        document=shell.replace('{{title}}',html.escape(title)).replace('{{page}}',page).replace('{{navigation}}',navigation(page,market_cfg['markets']))
        document=document.replace('{{content}}',(web_dir/'pages'/f'{template}.html').read_text(encoding='utf-8'))
        scripts=f'<script src="assets/routes.js?v={route_version}" defer></script>\n  <script src="assets/loader.js?v={ui_version}" defer></script>'
        atomic_text(output_dir/f'{page}.html',document.replace('{{scripts}}',scripts).replace('{{ui_version}}',ui_version))
    for path in web_dir.glob('*.js'):
        atomic_text(output_dir/'assets'/path.name,path.read_text(encoding='utf-8'))
    atomic_text(output_dir/'assets/styles.css',(web_dir/'styles.css').read_text(encoding='utf-8'))
    # Remove only the previous generated all-page bundle after routes are ready.
    (output_dir/'assets/data.js').unlink(missing_ok=True)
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
    return dict(pages=len(pages), assets=len(stats["assets"]), status=stats["status"], as_of_date=stats["as_of_date"], output=str(output_dir),
        package_bytes=package_bytes,package_budget_bytes=900_000_000,payload_bytes=payload_sizes)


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
