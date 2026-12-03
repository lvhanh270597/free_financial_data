"""Reference consumer: one assessment pins one build; artifacts fail independently."""
import hashlib
import json
import threading
import time
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urljoin
from urllib.request import Request, urlopen

from .publication import BASE_URL, BUILD_ID, IDENTITY_FIELDS, safe_path, verify_payload,decode_snapshot
from .readiness import evaluate
from .readiness import VN
from .sources import require
from .validation import validate_document


class SnapshotExpired(ValueError):
    """Restart the entire assessment or replay its verified archive."""


class ArtifactUnavailable(ValueError):
    """One artifact failed; other verified artifacts remain valid."""


def download(url):
    for attempt in range(2):
        try:
            with urlopen(Request(url,headers={'User-Agent':'FinancialSnapshotSession/1.2','Cache-Control':'no-cache'}),timeout=30) as response:
                raw=response.read(64_000_001)
                require(len(raw)<=64_000_000,'Artifact exceeds 64 MB')
                return raw
        except HTTPError as exc:
            if exc.code not in (408,429,500,502,503,504) or attempt:raise
        except OSError:
            if attempt:raise
        time.sleep(.5)


class SnapshotSession:
    def vietnam(self,symbol):
        from .vietnam import SYMBOL,approved
        require(isinstance(symbol,str) and SYMBOL.fullmatch(symbol),'Invalid Vietnam symbol')
        doc=self.get('vietnam/assets/'+symbol+'.json')
        require(doc['asset']['symbol']==symbol,'Vietnam symbol mismatch')
        return dict(build_id=self.build_id,asset=doc['asset'],quote=approved(doc,self.now),
                    calendar_windows=doc['calendar_windows'],technical=doc.get('technical'),conventions=doc['conventions'])

    def __init__(self,base_url=BASE_URL,loader=None,cache_dir=None,now=None):
        self.base_url=base_url.rstrip('/')+'/'
        self.loader=loader or download
        self.cache_root=Path(cache_dir) if cache_dir else None
        self.now=now or datetime.now(timezone.utc)
        self.fixed_now=now is not None
        self.documents={}
        self.audit=[]
        self.lock=threading.RLock()
        self.restart()

    def restart(self):
        with self.lock:self._pin()

    def _pin(self):
        if not self.fixed_now:self.now=datetime.now(timezone.utc)
        self.documents.clear()
        pointer=json.loads(self.loader(urljoin(self.base_url,'current.json')))
        require(BUILD_ID.fullmatch(pointer.get('build_id','')),'Invalid snapshot pointer')
        require(0<=(self.now.astimezone(VN).date()-date.fromisoformat(pointer['as_of_date'])).days<=3,'Current snapshot is stale/future; use an archive only for reproducibility')
        self.pointer=pointer
        self.build_id=pointer['build_id']
        self.folder=self.cache_root/self.build_id if self.cache_root else None
        path=f'snapshots/{self.build_id}/output_manifest.json'
        require(pointer['manifest_path']==path,'Manifest path mismatch')
        try:raw=self.loader(urljoin(self.base_url,path))
        except HTTPError as exc:
            if exc.code==404:raise SnapshotExpired(self.build_id) from exc
            raise
        self._accept_manifest(raw)
        if self.folder:
            self.folder.mkdir(parents=True,exist_ok=True)
            (self.folder/'current.json').write_text(json.dumps(pointer),encoding='utf-8')
            (self.folder/'output_manifest.json').write_bytes(raw)
        self.audit.append(dict(event='pinned',build_id=self.build_id,observed_at=self.now.isoformat()))

    def _accept_manifest(self,raw):
        require(len(raw)==self.pointer['manifest_bytes'] and hashlib.sha256(raw).hexdigest()==self.pointer['manifest_sha256'],'Manifest bytes/hash mismatch')
        manifest=json.loads(raw)
        require(manifest.get('manifest_kind')=='output_artifacts','Input manifest cannot serve as output manifest')
        require(manifest.get('schema_version')==1 and manifest.get('build_id')==self.build_id,'Manifest identity mismatch')
        require(manifest.get('schema_revision') in ('1.1','1.2','1.3'),'Unsupported manifest schema revision')
        for key in IDENTITY_FIELDS:require(manifest.get(key)==self.pointer.get(key),'Pointer/manifest metadata mismatch: '+key)
        transport=self.pointer.get('snapshot_transport')
        if transport is not None:require(isinstance(transport,dict) and transport.get('encoding')=='gzip' and transport.get('path_suffix')=='.gz','Unsupported snapshot transport')
        if manifest.get('schema_revision') in ('1.2','1.3'):
            validate_document(self.pointer,'current.json')
            validate_document(manifest,'output_manifest.json')
        self.manifest=manifest
        self.files={}
        for entry in manifest['files']:
            safe_path(Path('manifest-safety'),entry['path'])
            require(entry['path'] not in self.files,'Duplicate output artifact')
            self.files[entry['path']]=entry

    @classmethod
    def from_archive(cls,folder,now=None):
        folder=Path(folder)
        obj=cls.__new__(cls)
        obj.pointer=json.loads((folder/'current.json').read_text(encoding='utf-8'))
        obj.build_id=obj.pointer['build_id']
        require(BUILD_ID.fullmatch(obj.build_id),'Invalid archived build')
        obj.folder=folder
        obj.cache_root=folder.parent
        obj.now=now or datetime.now(timezone.utc)
        obj.fixed_now=now is not None
        obj.documents={}
        obj.audit=[]
        obj.lock=threading.RLock()
        obj.base_url=BASE_URL
        def offline(url):raise ArtifactUnavailable('Artifact absent from offline archive: '+url)
        obj.loader=offline
        obj._accept_manifest((folder/'output_manifest.json').read_bytes())
        return obj

    def bytes(self,name):
        if name not in self.files:raise ArtifactUnavailable('Artifact absent from pinned manifest: '+name)
        entry=self.files[name]
        cached=safe_path(self.folder,name) if self.folder else None
        raw=cached.read_bytes() if cached and cached.exists() else None
        if raw is None:
            packed=bool(self.pointer.get('snapshot_transport'))
            url=urljoin(self.base_url,f'snapshots/{self.build_id}/{name}'+('.gz' if packed else ''))
            try:raw=self.loader(url)
            except HTTPError as exc:
                if exc.code==404:
                    # An old pinned pointer can outlive the storage migration.
                    # Retry only the same build/artifact's lossless gzip form.
                    if not packed:
                        try:raw=self.loader(url+'.gz');packed=True
                        except HTTPError as missing:
                            if missing.code!=404:raise ArtifactUnavailable(url+': '+str(missing)) from missing
                        except OSError as missing:raise ArtifactUnavailable(url+': '+str(missing)) from missing
                        else:exc=None
                    if exc is not None:
                        try:self.loader(urljoin(self.base_url,self.pointer['manifest_path']))
                        except HTTPError as missing:
                            if missing.code==404:raise SnapshotExpired(self.build_id) from missing
                        raise ArtifactUnavailable(url+': '+str(exc)) from exc
                else:raise ArtifactUnavailable(url+': '+str(exc)) from exc
            except OSError as exc:raise ArtifactUnavailable(url+': '+str(exc)) from exc
            if packed:raw=decode_snapshot(raw,entry)
        verify_payload(raw,entry,self.build_id,self.manifest)
        if cached and not cached.exists():
            cached.parent.mkdir(parents=True,exist_ok=True)
            cached.write_bytes(raw)
        return raw

    def get(self,name):
        with self.lock:
            if name not in self.documents:self.documents[name]=json.loads(self.bytes(name))
            return self.documents[name]

    def price(self,asset_id,policy=None,purpose='daily_price'):
        item=self.get('skill_inputs.json')['assets'].get(asset_id)
        if item is None:raise ArtifactUnavailable('Asset absent: '+asset_id)
        return item,evaluate(item,self.now if self.fixed_now else datetime.now(timezone.utc),policy,purpose)

    def macro(self,code,policy=None):
        item=self.get('macro_skill_inputs.json')['indicators'].get(code)
        if item is None:raise ArtifactUnavailable('Indicator absent: '+code)
        return item,evaluate(item,self.now if self.fixed_now else datetime.now(timezone.utc),policy,'macro_level',macro=True)

    def research(self,dataset_id,field,policy=None):
        from .research import assess_field
        require(any(row['id']==dataset_id for row in self.get('research.json')['datasets']),'Unknown research dataset')
        document=self.get('datasets/'+dataset_id+'.json')
        calendars=self.get('calendars.json')['calendars'] if (policy or {}).get('required_completed_sessions') else None
        decision=assess_field(document,field,self.now if self.fixed_now else datetime.now(timezone.utc),policy,calendars)
        decision['build_id']=self.build_id
        self.audit.append(dict(event='research_field',dataset_id=dataset_id,field=field,decision=decision))
        return document,decision
