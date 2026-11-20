#!/usr/bin/env python3
"""Prepare a traceable draft preview from a received handoff; never publish it."""

import argparse
from datetime import datetime
import importlib.util
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from editorial_markdown import convert_article

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("handoff_receiver", ROOT / "scripts/receive-article-handoff.py")
receiver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(receiver)


def integrate(package, slug, replace_sample=None, metadata_approval=None, root=ROOT):
    root = Path(root).resolve()
    incoming = root / "docs/articles/handoffs/incoming"
    package = Path(package).resolve(strict=True)
    relative = package.relative_to(incoming.resolve())
    if len(relative.parts) != 3:
        raise ValueError("Choose an incoming <content_id>/<revision>/<locale> package")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise ValueError("Invalid proposed slug")
    topic = incoming / relative.parts[0]
    files = receiver.snapshot(topic)
    manifest_path = (Path(*relative.parts[1:]) / "delivery-manifest.md").as_posix()
    delivery = receiver.inspect_package(files, manifest_path, relative.parts[0])
    article_bytes = files[(Path(*relative.parts[1:]) / "article.md").as_posix()]
    metadata_bytes = files[(Path(*relative.parts[1:]) / "metadata.md").as_posix()]
    title, body, blocks = convert_article(article_bytes.decode("utf-8"))
    metadata_text = metadata_bytes.decode("utf-8")
    pairs = re.findall(r"^- (Locale|H1|Subtitle|HTML title|Meta description): (.+)$", metadata_text, re.M)
    fields = dict(pairs)
    locale_heading = re.search(r"^# Public metadata:\s*(\S+)\s*$", metadata_text, re.M)
    if "Locale" not in fields and locale_heading:
        fields["Locale"] = locale_heading[1]
    subtitle = next((block["text"] for block in blocks if block["tag"] == "subtitle"), None)
    required_fields = {"Locale", "H1", "HTML title", "Meta description"}
    if (len(pairs) != len(set(key for key, _ in pairs)) or not required_fields.issubset(fields) or
            fields["H1"] != title or fields["Locale"] != delivery["locale"] or
            ("Subtitle" in fields and fields["Subtitle"] != subtitle) or
            (subtitle is not None and fields.get("Subtitle") != subtitle)):
        raise ValueError("Metadata is missing, duplicated or does not match the article")
    if delivery["locale"] != "en-US":
        raise ValueError("Only en-US routes are currently configured")
    manifest = files[manifest_path].decode("utf-8")
    state = re.search(r"^\*\*Estado de entrega:\*\* `([^`]+)`", manifest, re.M)
    if not state:
        raise ValueError("Manifest must state its delivery status")
    name = delivery["content_id"] + "." + delivery["locale"]
    body_name, json_name = name + ".html", name + ".json"
    record = {"status": "draft", "preview_enabled": True,
        "content_id": delivery["content_id"], "slug": slug, "language": delivery["locale"],
        "title": title, "seo_title": fields["HTML title"], "description": fields["Meta description"],
        "body_file": body_name, "author": None, "published": None, "updated": None,
        "sources": [], "related": [], "product_invitation": False,
        "handoff": {"contract_version": delivery["contract_version"], "delivery_id": delivery["delivery_id"],
            "editorial_revision": receiver.field(manifest, "editorial_revision"),
            "source_delivery_status": state[1], "manifest_sha256": delivery["manifest_sha256"],
            "payload_sha256": delivery["payload_sha256"], "body_sha256": receiver.sha256(body.encode()),
            "metadata_approval_decision": metadata_approval, "release_approval_decision": None,
            "conversion": "editorial-markdown-subset/1"}}
    if subtitle is not None:
        record["subtitle"] = subtitle
    content = root / "content/articles"
    if replace_sample:
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", replace_sample):
            raise ValueError("Invalid sample reference")
        sample = json.loads((content / (replace_sample + ".json")).read_text())
        if sample["status"] != "sample" or sample["slug"] != slug:
            raise ValueError("Only a layout sample at the same proposed route may be replaced")
        record["replaces_sample"] = replace_sample
    outputs = {content / body_name: body, content / json_name: json.dumps(record, ensure_ascii=False, indent=2) + "\n"}
    for path, expected in outputs.items():
        if path.exists() and path.read_text() != expected:
            raise ValueError(f"Refusing to overwrite an existing integration: {path}")
    evidence = {"integration_schema": "local-integration/1", "event": "integrate-local-preview",
        "content_id": delivery["content_id"], "locale": delivery["locale"],
        "delivery_id": delivery["delivery_id"], "source_package": package.relative_to(root).as_posix(),
        "proposed_url": "https://www.trybetterday.com/articles/" + slug,
        "outputs": {p.relative_to(root).as_posix(): receiver.sha256(t.encode()) for p, t in outputs.items()},
        "handoff": record["handoff"], "body_blocks": len(blocks), "publication": "unknown",
        "public_check": "not-checked", "publication_receipt": False}
    evidence_path = root / "docs/articles/handoffs/integrations" / (delivery["delivery_id"] + ".json")
    if evidence_path.exists():
        previous = json.loads(evidence_path.read_text())
        previous.pop("integrated_at", None)
        if previous != evidence:
            raise ValueError("Integration evidence differs; preserve it and review the change")
    content.mkdir(parents=True, exist_ok=True)
    for path, expected in outputs.items():
        if not path.exists():
            with path.open("x") as output:
                output.write(expected)
    if not evidence_path.exists():
        evidence_path.parent.mkdir(parents=True, exist_ok=True)
        evidence["integrated_at"] = datetime.now(ZoneInfo("Europe/Madrid")).isoformat()
        with evidence_path.open("x") as output:
            output.write(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n")
    return content / json_name


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("--slug", required=True)
    parser.add_argument("--replace-sample")
    parser.add_argument("--metadata-approval", help="Existing human decision ID; this command grants no approval")
    args = parser.parse_args()
    try:
        output = integrate(args.package, args.slug, args.replace_sample, args.metadata_approval)
        print(f"Draft integrated for local preview: {output}")
    except (ValueError, KeyError, OSError) as error:
        parser.exit(1, f"Integration failed: {error}\n")
