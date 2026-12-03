"""Versioned data artifacts, immutable retained snapshots, and pointer-last publication."""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import tempfile
import uuid
import zlib
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from .sources import git_metadata, require

BASE_URL = "https://lvhanh270597.github.io/free_financial_data/data/"
RETAIN_BUILDS = 3
RETAIN_HOURS = 24
BUILD_ID = re.compile(r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}")
IDENTITY_FIELDS = ("schema_version", "schema_revision", "build_id", "generated_at_utc", "as_of_date", "as_of_timezone", "producer")


def identity(metadata):
    return {key: metadata[key] for key in IDENTITY_FIELDS if key in metadata}


def new_build(root, config_path, as_of):
    now = datetime.now(timezone.utc)
    digest = hashlib.sha256()
    for path in sorted((root / "asset_stats").glob("*.py")):
        digest.update(path.name.encode() + b"\0" + path.read_bytes().replace(b"\r\n", b"\n"))
    return dict(schema_version=1, schema_revision="1.3", build_id=now.strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:12],
                generated_at_utc=now.isoformat(timespec="seconds"), as_of_date=as_of.isoformat(), as_of_timezone="Asia/Saigon",
                producer=dict(**git_metadata(root), code_sha256=digest.hexdigest(),
                              config_sha256=hashlib.sha256(config_path.read_bytes()).hexdigest(), formula_version="asset_stats/1.3"))


def safe_path(root, relative):
    require(isinstance(relative, str) and "\\" not in relative, "Unsafe manifest path")
    require(not any(c in relative for c in ('%','?','#','\x00')),'Encoded/query/fragment artifact path is not permitted')
    part = PurePosixPath(relative)
    require(str(part)==relative and ':' not in relative and not any(p.endswith((' ','.')) or p.split('.')[0].upper() in
        {'CON','PRN','AUX','NUL',*[f'COM{i}' for i in range(1,10)],*[f'LPT{i}' for i in range(1,10)]} for p in part.parts),'Noncanonical/reserved artifact path')
    require(not part.is_absolute() and part.parts and not any(p in (".", "..") for p in part.parts), "Unsafe manifest path")
    result = root.joinpath(*part.parts)
    require(result.resolve().is_relative_to(root.resolve()) and not result.is_symlink(), "Artifact leaves its directory")
    return result


def write_text(path, text):
    from .build import atomic_text
    atomic_text(path, text)


def atomic_bytes(path,payload):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists() and path.read_bytes()==payload:return
    descriptor,name=tempfile.mkstemp(prefix=path.name+'.',suffix='.tmp',dir=path.parent)
    temporary=Path(name)
    try:
        with os.fdopen(descriptor,'wb') as stream:stream.write(payload)
        os.replace(temporary,path)
    finally:temporary.unlink(missing_ok=True)


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"


def gzip_bytes(payload):
    """Stable gzip header: no filename, creation clock or host OS metadata."""
    output=io.BytesIO()
    with gzip.GzipFile(fileobj=output,mode='wb',filename='',mtime=0,compresslevel=6) as stream:stream.write(payload)
    return output.getvalue()


def decode_snapshot(payload,entry):
    limit=entry['bytes']
    require(type(limit) is int and 0<=limit<=64_000_000,'Invalid snapshot expansion size')
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(payload),mode='rb') as stream:decoded=stream.read(limit+1)
    except (OSError,EOFError,zlib.error) as exc:raise ValueError('Invalid gzip snapshot: '+entry['path']) from exc
    require(len(decoded)==limit,'Gzip snapshot expansion size mismatch: '+entry['path'])
    # The original manifest pins the decompressed bytes, including for older
    # snapshots whose manifest predates this lossless storage representation.
    require(hashlib.sha256(decoded).hexdigest()==entry['sha256'],'Gzip snapshot SHA-256 mismatch: '+entry['path'])
    return decoded


def read_snapshot_payload(folder,entry):
    path=safe_path(folder,entry['path'])
    if path.exists():return path.read_bytes()
    packed=safe_path(folder,entry['path']+'.gz')
    return decode_snapshot(packed.read_bytes(),entry)


def pack_snapshot(folder):
    """Change storage only; preserve every original manifest byte and hash."""
    manifest=verify_snapshot(folder);changed=False
    for entry in manifest['files']:
        path=safe_path(folder,entry['path'])
        if not path.exists():continue
        original=path.read_bytes();packed=safe_path(folder,entry['path']+'.gz')
        payload=gzip_bytes(original)
        require(decode_snapshot(payload,entry)==original,'Snapshot compression changed original bytes')
        atomic_bytes(packed,payload)
        require(decode_snapshot(packed.read_bytes(),entry)==original,'Stored snapshot compression failed verification')
        path.unlink();changed=True
    if changed:verify_snapshot(folder,manifest['build_id'])
    return manifest


def compressed_pointer(pointer):
    return dict(pointer,snapshot_transport=dict(encoding='gzip',path_suffix='.gz',
        integrity='Manifest bytes/sha256 describe the original decompressed JSON/CSV; output_manifest.json stays uncompressed'),
        read_protocol='Pin current.json and its original output manifest; append snapshot_transport.path_suffix to snapshot artifact URLs, decompress, then verify original bytes/hash. Current legacy JSON/CSV aliases remain uncompressed.')


def pack_snapshots(output):
    pointer,manifest=verify_current(output)
    for folder in sorted((output/'snapshots').iterdir()):
        if folder.is_dir() and BUILD_ID.fullmatch(folder.name):
            require(not folder.is_symlink() and folder.resolve().parent==(output/'snapshots').resolve(),'Unsafe snapshot packing target')
            pack_snapshot(folder)
    pointer=compressed_pointer(pointer)
    write_text(output/'current.json',encode(pointer))
    verify_current(output)
    return pointer


def finalize(stage, context):
    for path in sorted(stage.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix == ".json":
            value = json.loads(path.read_text(encoding="utf-8"))
            value.update(context)
            write_text(path, encode(value))
        elif path.suffix == ".csv":
            reader = csv.DictReader(io.StringIO(path.read_text(encoding="utf-8")))
            fields = list(reader.fieldnames or [])
            extra = {key: context[key] for key in IDENTITY_FIELDS if key != "producer"}
            fields += [key for key in extra if key not in fields]
            output = io.StringIO(newline="")
            writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(dict(row, **extra) for row in reader)
            write_text(path, output.getvalue())


def manifest_for(stage, context):
    from .vietnam import finalize_index
    finalize_index(stage)
    files = []
    for path in sorted(stage.rglob("*")):
        if path.is_file():
            relative = path.relative_to(stage).as_posix()
            payload = path.read_bytes()
            files.append(dict(path=relative, url=f"{BASE_URL}snapshots/{context['build_id']}/{relative}",
                              legacy_url=BASE_URL + relative, sha256=hashlib.sha256(payload).hexdigest(), bytes=len(payload),
                              media_type="application/json" if path.suffix == ".json" else "text/csv"))
    return dict(**context, manifest_kind="output_artifacts", files=files,
                manifest_self_hash="Excluded to avoid circular hashes; current.json pins this manifest's bytes/hash",
                retention=dict(builds=RETAIN_BUILDS,minimum_hours=RETAIN_HOURS,availability="At least 3 builds plus all builds younger than 24 hours; Git history preserves older artifacts"))


def verify_payload(payload, entry, expected_id, context=None):
    require(len(payload) == entry["bytes"], f"Size mismatch: {entry['path']}")
    require(hashlib.sha256(payload).hexdigest() == entry["sha256"], f"SHA-256 mismatch: {entry['path']}")
    if entry["media_type"] == "application/json":
        document = json.loads(payload)
        require(document.get('schema_revision') in ('1.1','1.2','1.3'),'Unsupported artifact schema revision')
        require(document.get("schema_version") == 1 and document.get("build_id") == expected_id,
                f"Schema/build mismatch: {entry['path']}")
        for key in IDENTITY_FIELDS:
            if context:
                require(document.get(key) == context[key], f"Build metadata mismatch ({key}): {entry['path']}")
        if document.get('schema_revision') in ('1.2','1.3'):
            from .validation import validate_document
            validate_document(document,entry['path'])
    else:
        reader = csv.DictReader(io.StringIO(payload.decode("utf-8")))
        require("build_id" in (reader.fieldnames or []), f"CSV lacks build_id: {entry['path']}")
        for row in reader:
            require(row["build_id"] == expected_id, f"CSV build mismatch: {entry['path']}")
            if context:
                require(all(row[key] == str(context[key]) for key in ("as_of_date", "as_of_timezone", "generated_at_utc", "schema_revision")),
                        f"CSV build metadata mismatch: {entry['path']}")


def verify_snapshot(folder, expected_id=None):
    manifest = json.loads((folder / "output_manifest.json").read_text(encoding="utf-8"))
    build_id = manifest.get("build_id")
    require(isinstance(build_id, str) and BUILD_ID.fullmatch(build_id), "Invalid build identity")
    require(expected_id is None or expected_id == build_id, "Unexpected snapshot build")
    require(manifest.get("schema_version") == 1 and manifest.get("manifest_kind") == "output_artifacts", "Invalid output manifest")
    seen = set()
    for entry in manifest["files"]:
        require(entry["path"] not in seen, "Duplicate manifest path")
        seen.add(entry["path"])
        verify_payload(read_snapshot_payload(folder,entry), entry, build_id, manifest)
    require({"statistics.json", "skill_inputs.json", "chart_series.json", "source_manifest.json", "history/index.json"} <= seen,
            "Required endpoint missing from manifest")
    if manifest.get('schema_revision') in ('1.2','1.3'):
        from .validation import validate_cross_files
        entries={entry['path']:entry for entry in manifest['files']}
        validate_cross_files(folder,lambda name:read_snapshot_payload(folder,entries[name]))
    return manifest


def old_alias_paths(output):
    if not (output / "current.json").exists():
        return set()
    _, manifest = verify_current(output, verify_aliases=False)
    return {entry["path"] for entry in manifest["files"]}


def remove_old_aliases(output, previous, current):
    for relative in previous - current:
        require(relative not in ("current.json", "output_manifest.json") and not relative.startswith("snapshots/"), "Unsafe managed alias")
        target = safe_path(output, relative)
        require(target.suffix in (".json", ".csv"), "Unexpected managed alias type")
        target.unlink(missing_ok=True)


def prune_snapshots(root, current_id, keep_count=RETAIN_BUILDS):
    require(BUILD_ID.fullmatch(current_id), "Invalid current snapshot")
    require(type(keep_count) is int and keep_count >= 1, "Invalid retention count")
    if not root.exists():
        return
    folders = sorted((p for p in root.iterdir() if p.is_dir() and BUILD_ID.fullmatch(p.name)), key=lambda p: p.name, reverse=True)
    keep = {current_id}
    keep.update(p.name for p in [p for p in folders if p.name != current_id][:keep_count - 1])
    if keep_count==RETAIN_BUILDS:
        now=datetime.now(timezone.utc)
        for folder in folders:
            created=datetime.strptime(folder.name[:16],'%Y%m%dT%H%M%SZ').replace(tzinfo=timezone.utc)
            if 0<=(now-created).total_seconds()<=RETAIN_HOURS*3600:
                keep.add(folder.name)
    for folder in folders:
        if folder.name not in keep:
            # Recursive removal is limited to validated snapshot IDs directly under the explicit snapshot root.
            require(folder.resolve().parent == root.resolve() and not folder.is_symlink(), "Unsafe snapshot pruning target")
            shutil.rmtree(folder)


def publish(stage, output, context):
    finalize(stage, context)
    manifest = manifest_for(stage, context)
    write_text(stage / "output_manifest.json", encode(manifest))
    verify_snapshot(stage, context["build_id"])
    output.mkdir(parents=True, exist_ok=True)
    previous = old_alias_paths(output)
    snapshot = output / "snapshots" / context["build_id"]
    require(not snapshot.exists(), "Immutable snapshot already exists")
    snapshot.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(stage, snapshot)
    verify_snapshot(snapshot, context["build_id"])
    remove_old_aliases(output, previous, {entry["path"] for entry in manifest["files"]})
    for entry in manifest["files"]:
        relative = entry["path"]
        write_text(safe_path(output, relative), safe_path(snapshot, relative).read_text(encoding="utf-8"))
    write_text(output / "output_manifest.json", (snapshot / "output_manifest.json").read_text(encoding="utf-8"))
    raw_manifest = (snapshot / "output_manifest.json").read_bytes()
    pointer = dict(**context, snapshot_path=f"snapshots/{context['build_id']}/", manifest_path=f"snapshots/{context['build_id']}/output_manifest.json",
                   manifest_url=f"{BASE_URL}snapshots/{context['build_id']}/output_manifest.json",
                   manifest_sha256=hashlib.sha256(raw_manifest).hexdigest(), manifest_bytes=len(raw_manifest),
                   read_protocol="Pin current.json once; verify its manifest; fetch only that snapshot's URLs and verify every artifact")
    # Compatibility aliases may be read independently; consistent multi-file readers must pin this pointer.
    write_text(output / "current.json", encode(pointer))
    prune_snapshots(output / "snapshots", context["build_id"])
    return pack_snapshots(output)


def verify_current(data_dir, verify_aliases=True):
    pointer = json.loads((data_dir / "current.json").read_text(encoding="utf-8"))
    require(BUILD_ID.fullmatch(pointer.get("build_id", "")), "Invalid pointer build")
    expected = f"snapshots/{pointer['build_id']}/output_manifest.json"
    require(pointer["manifest_path"] == expected, "Pointer manifest path mismatch")
    path = safe_path(data_dir, expected)
    payload = path.read_bytes()
    require(len(payload) == pointer["manifest_bytes"] and hashlib.sha256(payload).hexdigest() == pointer["manifest_sha256"], "Pointer/manifest hash mismatch")
    manifest = verify_snapshot(path.parent, pointer["build_id"])
    for key in IDENTITY_FIELDS:
        require(manifest.get(key) == pointer.get(key), f"Pointer/manifest metadata mismatch: {key}")
    if verify_aliases:
        for entry in manifest["files"]:
            verify_payload(safe_path(data_dir, entry["path"]).read_bytes(), entry, pointer["build_id"], manifest)
        require((data_dir / "output_manifest.json").read_bytes() == payload, "Output manifest alias mismatch")
    return pointer, manifest


def copy_public_data(data_dir, destination):
    pointer, manifest = verify_current(data_dir)
    previous = old_alias_paths(destination)
    remove_old_aliases(destination, previous, {entry["path"] for entry in manifest["files"]})
    for entry in manifest["files"]:
        relative = entry["path"]
        write_text(safe_path(destination, relative), safe_path(data_dir, relative).read_text(encoding="utf-8"))
    write_text(destination / "output_manifest.json", (data_dir / "output_manifest.json").read_text(encoding="utf-8"))
    for folder in sorted((data_dir / "snapshots").iterdir()):
        if not folder.is_dir() or not BUILD_ID.fullmatch(folder.name):
            continue
        old = verify_snapshot(folder)
        target=destination/'snapshots'/folder.name
        # Copy exact compressed bytes when present, then pack any legacy source
        # snapshot. Current JSON aliases above retain their original URLs/bytes.
        for entry in old['files']:
            relative=entry['path'];source=safe_path(folder,relative)
            if source.exists():write_text(safe_path(target,relative),source.read_text(encoding='utf-8'))
            else:atomic_bytes(safe_path(target,relative+'.gz'),safe_path(folder,relative+'.gz').read_bytes())
        write_text(target/'output_manifest.json',(folder/'output_manifest.json').read_text(encoding='utf-8'))
        pack_snapshot(target)
    write_text(destination / "current.json", encode(compressed_pointer(pointer)))
    prune_snapshots(destination / "snapshots", pointer["build_id"])
    verify_current(destination)
