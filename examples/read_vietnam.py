"""Pin one snapshot and read Vietnam prices and statistics, with current-use gates."""
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from asset_stats.client import SnapshotSession

session=SnapshotSession(cache_dir='.vietnam-cache')
index=session.get('vietnam/index.json')
print('Universe:',index['stock_count'],'stocks;',index['index_count'],'indices')
for symbol in (sys.argv[1:] or ['VNINDEX','FPT','HPG']):
    result=session.vietnam(symbol.upper())
    print(json.dumps(result,ensure_ascii=False,indent=2))
