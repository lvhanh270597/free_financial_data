"""Publish dated independent-source checks and their original bytes as evidence."""
import hashlib
from .sources import require


def load_comparison(reader):
    directory='macro_data/data/evidence'
    path=directory+'/comparison_report.json'
    if not reader.path(path).exists():return dict(status='not_performed',checks=[],reason='No independent comparison report in upstream checkout')
    report=reader.json(path)
    documents={}
    for name,source in report['sources'].items():
        payload=reader.payload(directory+'/'+source['path'])
        require(hashlib.sha256(payload).hexdigest()==source['sha256'],'Independent source evidence hash mismatch')
        documents[name]=dict(original_utf8_text=payload.decode('utf-8'),sha256=source['sha256'],source_url=source['url'],retrieved_at=source['retrieved_at'])
    changed=[]
    for relative,digest in report.get('warehouse_input_sha256',{}).items():
        current=hashlib.sha256(reader.payload(relative).replace(b'\r\n',b'\n')).hexdigest()
        if current!=digest:changed.append(relative)
    return dict(report,original_source_documents=documents,inputs_changed_since_check=changed,
                status='inputs_changed_since_comparison' if changed else report['status'])
