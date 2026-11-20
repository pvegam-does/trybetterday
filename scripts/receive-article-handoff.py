#!/usr/bin/env python3
"""Receive an exact topic handoff locally; never integrate or publish content."""

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
STORAGE = ROOT / "docs/articles/handoffs"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def snapshot(folder):
    result = {}
    for path in sorted(folder.rglob("*")):
        if path.name == ".DS_Store":
            continue
        if path.is_symlink():
            raise ValueError(f"Symlinks are not accepted: {path}")
        if path.is_file():
            result[path.relative_to(folder).as_posix()] = path.read_bytes()
    return result


def field(text, name):
    matches = re.findall(r"^\*\*" + re.escape(name) + r":\*\*\s*(.+)$", text, re.M)
    if len(matches) != 1:
        raise ValueError(f"Manifest needs exactly one {name}")
    return matches[0].strip()


def inspect_package(files, manifest_path, content_id):
    text = files[manifest_path].decode("utf-8")
    base = Path(manifest_path).parent
    values = {key: field(text, key) for key in ("contract_version", "delivery_id", "content_id", "locale")}
    if values["contract_version"] != "1.0":
        raise ValueError("Unsupported contract version; review compatibility before receiving")
    if values["content_id"] != content_id or values["locale"] != base.name:
        raise ValueError("Manifest identity or locale does not match its folder")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", values["delivery_id"]):
        raise ValueError("Invalid delivery_id")
    rows = re.findall(r"^\|\s*\[[^\]]+\]\(([^)]+)\)\s*\|[^|]*\|\s*`?([a-f0-9]{64})`?\s*\|\s*$", text, re.M)
    payloads = {}
    for filename, expected in rows:
        relative = Path(filename)
        if relative.is_absolute() or ".." in relative.parts or filename in payloads:
            raise ValueError("Invalid or repeated payload path")
        path = (base / relative).as_posix()
        if path not in files or sha256(files[path]) != expected:
            raise ValueError(f"Payload checksum mismatch or missing file: {path}")
        payloads[filename] = expected
    if not {"article.md", "metadata.md"}.issubset(payloads):
        raise ValueError("Manifest must identify article.md and metadata.md checksums")
    return {**values, "revision_folder": base.parent.name,
        "manifest": manifest_path, "manifest_sha256": sha256(files[manifest_path]),
        "payload_sha256": payloads, "approval_assessment": "not-evaluated"}


def receive(source, storage=STORAGE):
    source = Path(source)
    if source.is_symlink():
        raise ValueError("Source must be a real topic folder, not a symlink")
    source = source.resolve(strict=True)
    if not source.is_dir() or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", source.name):
        raise ValueError("Pass the topic folder, e.g. how-to-reflect-on-your-day")
    files = snapshot(source)
    manifests = sorted(path for path in files if len(Path(path).parts) == 3 and Path(path).name == "delivery-manifest.md")
    if not manifests:
        raise ValueError("Expected <topic>/<revision>/<locale>/delivery-manifest.md")
    if any(len(Path(path).parts) < 2 for path in files):
        raise ValueError("Place contextual files within their revision folder")
    packages = [inspect_package(files, path, source.name) for path in manifests]
    if len({p["delivery_id"] for p in packages}) != len(packages):
        raise ValueError("Duplicate delivery_id in source")
    revisions = sorted({Path(path).parts[0] for path in files})
    if set(revisions) != {p["revision_folder"] for p in packages}:
        raise ValueError("Every revision needs at least one delivery manifest")
    fingerprints = {path: {"sha256": sha256(data), "bytes": len(data)} for path, data in files.items()}
    digest = sha256(json.dumps(fingerprints, sort_keys=True, separators=(",", ":")).encode())
    destination = Path(storage) / "incoming" / source.name
    # Reject conflicts before writing any revision; existing snapshots are immutable.
    for revision in revisions:
        target = destination / revision
        selected = {str(Path(path).relative_to(revision)): data for path, data in files.items() if Path(path).parts[0] == revision}
        if target.exists() and (not target.is_dir() or snapshot(target) != selected):
            raise ValueError(f"Existing revision differs: {target}. Preserve it and resolve the conflict; do not overwrite.")
    if destination.exists():
        existing = snapshot(destination)
        for path in existing:
            if len(Path(path).parts) == 3 and Path(path).name == "delivery-manifest.md":
                old = inspect_package(existing, path, source.name)
                for package in packages:
                    if old["delivery_id"] == package["delivery_id"] and (old["manifest_sha256"] != package["manifest_sha256"] or old["manifest"] != package["manifest"]):
                        raise ValueError("delivery_id already used by a different package")
    receipt_path = Path(storage) / "receipts" / f"receive-{source.name}-{digest[:16]}.json"
    if receipt_path.exists():
        receipt = json.loads(receipt_path.read_text())
        if receipt["snapshot_sha256"] != digest or not all((destination / p).is_file() and (destination / p).read_bytes() == data for p, data in files.items()):
            raise ValueError("Receipt exists but received files differ or are missing")
        return receipt_path, False
    destination.mkdir(parents=True, exist_ok=True)
    for revision in revisions:
        target = destination / revision
        if target.exists():
            continue
        with TemporaryDirectory(prefix=".receiving-", dir=destination.parent) as temporary:
            staged = Path(temporary) / revision
            staged.mkdir()
            for path, data in files.items():
                relative = Path(path)
                if relative.parts[0] == revision:
                    output = staged / relative.relative_to(revision)
                    output.parent.mkdir(parents=True, exist_ok=True)
                    output.write_bytes(data)
            staged.rename(target)
    receipt = {"receipt_schema": "local-intake/1", "event": "receive-for-review",
        "received_at": datetime.now(ZoneInfo("Europe/Madrid")).isoformat(),
        "source_project": "not-inferred", "source_path": str(source),
        "destination_project": "trybetterday", "destination_path": str(destination.resolve()),
        "content_id": source.name, "snapshot_sha256": digest, "files": fingerprints,
        "packages": packages, "integration": "not-started", "publication": "unknown",
        "public_check": "not-checked", "publication_receipt": False}
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    with receipt_path.open("x") as output:
        output.write(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
    return receipt_path, True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Complete topic folder from handoffs/outgoing")
    args = parser.parse_args()
    try:
        receipt, created = receive(args.source)
        print(("Received for review" if created else "Already received; unchanged") + f": {receipt}")
    except (ValueError, OSError, KeyError) as error:
        parser.exit(1, f"Reception failed: {error}\n")
