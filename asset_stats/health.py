"""Operational facts about a prepared build; post-deploy smoke is separate evidence."""


def health(assets,macro,context):
    price={}
    for pid,item in assets.items():
        q=item.get('quality',{})
        price[pid]=dict(status=item['status'],latest_source_period=item.get('latest_source_observation',{}).get('date'),
            latest_quoted_period=(item.get('latest_quoted_observation') or {}).get('date'),
            latest_usable_period=(item.get('latest_usable') or {}).get('date'),source_fetch=q.get('source_fetch'),
            freshness=q.get('freshness'),readiness=q.get('readiness'),technical_availability=q.get('indicator_availability'))
    indicators={pid:dict(status=item['status'],target_period=item.get('target_period') or item.get('coverage',{}).get('last_source_period'),
        last_computable_period=(item.get('latest') or {}).get('date'),missing_dependencies=item.get('missing_dependencies',[]),
        source_fetch=item.get('quality',{}).get('source_fetch'),freshness=item.get('quality',{}).get('freshness'),
        readiness=item.get('quality',{}).get('readiness')) for pid,item in (macro or {}).get('indicators',{}).items()}
    return dict(**context,publication_phase='prepared; current.json advances only after local verification',
        publish_and_smoke_evidence=dict(workflow_runs_url='https://github.com/lvhanh270597/free_financial_data/actions/workflows/deploy-pages.yml',
            report_artifact='pages-endpoint-verification/deploy_smoke.json',
            reason='Post-deploy results cannot be truthfully written into an already immutable snapshot'),
        assets=price,indicators=indicators,
        summary=dict(asset_errors=sum(item['status']=='error' for item in price.values()),
            asset_current_ready=sum((item.get('readiness') or {}).get('daily_price',{}).get('ready_for_use',False) for item in price.values()),
            macro_errors=sum(item['status']=='error' for item in indicators.values()),
            macro_current_ready=sum((item.get('readiness') or {}).get('ready_for_use',False) for item in indicators.values())),
        convention='Numerical/historical results can remain available when current-use policies refuse them; build time never refreshes observations or source evidence')
