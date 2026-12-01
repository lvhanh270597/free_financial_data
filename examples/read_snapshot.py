"""Pin one public snapshot and verify selected inputs. Python 3.10+, no dependencies."""
import hashlib
import json
from urllib.parse import urljoin
from urllib.request import Request, urlopen

BASE = 'https://lvhanh270597.github.io/free_financial_data/data/'


def get(path):
    with urlopen(Request(urljoin(BASE, path), headers={'User-Agent':'FinancialDataSnapshotExample/1.1', 'Cache-Control':'no-cache'}), timeout=30) as response:
        return response.read()


def inputs():
    pointer = json.loads(get('current.json'))
    build_id = pointer['build_id']
    expected_path = f'snapshots/{build_id}/output_manifest.json'
    if pointer['manifest_path'] != expected_path:
        raise ValueError('Pointer path mismatch')
    raw = get(expected_path)
    if len(raw) != pointer['manifest_bytes'] or hashlib.sha256(raw).hexdigest() != pointer['manifest_sha256']:
        raise ValueError('Manifest hash mismatch')
    manifest = json.loads(raw)
    if manifest['schema_version'] != 1 or manifest['build_id'] != build_id:
        raise ValueError('Manifest schema/build mismatch')
    files = {entry['path']: entry for entry in manifest['files']}
    result = {}
    for name in ('skill_inputs.json', 'macro_skill_inputs.json'):
        entry = files[name]
        raw = get(f'snapshots/{build_id}/{name}')
        if len(raw) != entry['bytes'] or hashlib.sha256(raw).hexdigest() != entry['sha256']:
            raise ValueError('Artifact hash mismatch: ' + name)
        value = json.loads(raw)
        if value['schema_version'] != 1 or value['build_id'] != build_id:
            raise ValueError('Mixed build/schema: ' + name)
        result[name] = value
    return build_id, result


if __name__ == '__main__':
    build_id, documents = inputs()
    asset = documents['skill_inputs.json']['assets']['bitcoin']
    macro = documents['macro_skill_inputs.json']['indicators']['DFII10']
    print(json.dumps(dict(build_id=build_id, bitcoin=asset, DFII10=macro), ensure_ascii=True, indent=2))
