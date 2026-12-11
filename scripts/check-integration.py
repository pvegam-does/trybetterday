#!/usr/bin/env python3
"""Verify handoff conversion, traceability, explicit preview, and release isolation."""

from contextlib import redirect_stdout
import hashlib
from html.parser import HTMLParser
import importlib.util
from io import StringIO
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from editorial_markdown import convert_article

ROOT = Path(__file__).resolve().parents[1]


def module(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / filename)
    instance = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(instance)
    return instance


integration = module("integration", "integrate-article-handoff.py")
builder = module("builder", "build-editorial.py")


class TextBlocks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.texts = []

    def handle_data(self, data):
        if data.strip():
            self.texts.append(data)


class IntegrationChecks(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        for folder in ("public", "assets"):
            shutil.copytree(ROOT / folder, self.root / folder)
        content = self.root / "content/articles"
        content.mkdir(parents=True)
        for suffix in ("json", "html"):
            shutil.copyfile(ROOT / f"content/articles/reflect-without-writing.{suffix}", content / f"reflect-without-writing.{suffix}")
        self.package = self.root / "docs/articles/handoffs/incoming/test-topic/v1/en-US"
        self.package.mkdir(parents=True)
        self.source = "# A real title\n\nIt isn't a slogan & it preserves punctuation.\n\n## An ordinary detail\n\nHere's a fictional example:\n\n> “The shelf is up.”\n\nLeave it there.\n"
        (self.package / "article.md").write_text(self.source)
        (self.package / "metadata.md").write_text("# Public metadata\n\n- Locale: en-US\n- H1: A real title\n- HTML title: A real title\n- Meta description: A specific description.\n")
        self.update_manifest()
        builder.ROOT, builder.CONTENT = self.root, content

    def tearDown(self):
        builder.ROOT, builder.CONTENT = ROOT, ROOT / "content/articles"
        self.temp.cleanup()

    def update_manifest(self):
        text = "**contract_version:** 1.0\n**delivery_id:** test-topic-v1-en-US\n**content_id:** test-topic\n**locale:** en-US\n**editorial_revision:** v1\n**Estado de entrega:** `prepared`; local only\n"
        for name in ("article.md", "metadata.md"):
            digest = hashlib.sha256((self.package / name).read_bytes()).hexdigest()
            text += f"| [{name}]({name}) | Payload | {digest} |\n"
        (self.package / "delivery-manifest.md").write_text(text)

    def integrate(self):
        return integration.integrate(self.package, "reflect-on-your-day-without-writing", "reflect-without-writing", "TEST-META", self.root)

    def build(self, preview):
        with redirect_stdout(StringIO()):
            builder.build(preview)
        return self.root / (".preview" if preview else "dist")

    def test_conversion_preserves_text_and_omits_h1_from_body(self):
        title, body, _ = convert_article(self.source)
        self.assertEqual(title, "A real title")
        self.assertNotIn("<h1", body)
        parser = TextBlocks()
        parser.feed(body)
        self.assertEqual(parser.texts, ["It isn't a slogan & it preserves punctuation.", "An ordinary detail", "Here's a fictional example:", "“The shelf is up.”", "Leave it there."])

    def test_idempotent_draft_has_traceability_without_public_dates_or_cta(self):
        path = self.integrate()
        before = path.read_bytes()
        self.assertEqual(path, self.integrate())
        self.assertEqual(before, path.read_bytes())
        data = json.loads(before)
        self.assertEqual(data["status"], "draft")
        self.assertEqual(data["content_id"], "test-topic")
        self.assertEqual(data["handoff"]["source_delivery_status"], "prepared")
        self.assertIsNone(data["published"])
        self.assertFalse(data["product_invitation"])

    def test_preview_replaces_sample_and_release_excludes_integration(self):
        self.integrate()
        preview = self.build(True)
        index = (preview / "articles/index.html").read_text()
        self.assertIn("A real title", index)
        self.assertNotIn("Layout sample", index)
        page = (preview / "articles/reflect-on-your-day-without-writing.html").read_text()
        self.assertIn('content="noindex, nofollow"', page)
        self.assertNotIn('class="product-invitation"', page)
        self.assertNotIn('class="byline"', page)
        release = self.build(False)
        self.assertFalse((release / "articles/reflect-on-your-day-without-writing.html").exists())
        self.assertNotIn("A real title", (release / "index.html").read_text())

    def test_changed_input_fails_checksum_before_writing(self):
        (self.package / "article.md").write_text(self.source + "Changed.")
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.integrate()
        self.assertFalse((self.root / "content/articles/test-topic.en-US.json").exists())

    def test_body_drift_is_detected_by_builder(self):
        self.integrate()
        (self.root / "content/articles/test-topic.en-US.html").write_text("Changed body")
        with self.assertRaisesRegex(ValueError, "recorded handoff"):
            self.build(True)

    def test_handoff_cannot_be_released_by_changing_status_alone(self):
        path = self.integrate()
        data = json.loads(path.read_text())
        data.update(status="approved", published="2026-11-20")
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "release approval"):
            self.build(False)

    def test_unsupported_markdown_fails_instead_of_losing_formatting(self):
        for body in ("- A list item", "**Emphasized words**", "# Another H1"):
            with self.subTest(body=body), self.assertRaises(ValueError):
                convert_article("# Title\n\n" + body)

    def test_inline_links_keep_label_and_only_allow_https_or_site_paths(self):
        _, body, blocks = convert_article("# Title\n\nRead [Betterday’s overview](https://www.trybetterday.com/) & [support](/support).")
        self.assertIn('<a href="https://www.trybetterday.com/">Betterday’s overview</a> &amp; <a href="/support">support</a>.', body)
        self.assertEqual(blocks[0]["text"], "Read Betterday’s overview & support.")
        _, body, _ = convert_article("# Title\n\n[A guide](https://example.com/a?b=1&c=2)")
        self.assertIn('href="https://example.com/a?b=1&amp;c=2"', body)
        for link in ("[x](javascript:alert(1))", "[x](http://example.com/)", "[x](//example.com/)",
                "[x](https://example.com/\"onmouseover)", "[*x*](https://example.com/)", "[x] (https://example.com/)"):
            with self.subTest(link=link), self.assertRaises(ValueError):
                convert_article("# Title\n\n" + link)

    def test_metadata_heading_must_match_approved_prose(self):
        file = self.package / "metadata.md"
        file.write_text(file.read_text().replace("- H1: A real title", "- H1: Another title"))
        self.update_manifest()
        with self.assertRaisesRegex(ValueError, "does not match"):
            self.integrate()

    def test_future_release_keeps_canonical_and_excludes_internal_provenance(self):
        path = self.integrate()
        data = json.loads(path.read_text())
        data.update(status="approved", published="2026-11-20")
        data["handoff"]["release_approval_decision"] = "TEST-RELEASE"
        path.write_text(json.dumps(data))
        output = self.build(False)
        page = (output / "articles/reflect-on-your-day-without-writing.html").read_text()
        self.assertIn('rel="canonical" href="https://www.trybetterday.com/articles/reflect-on-your-day-without-writing"', page)
        self.assertNotIn("test-topic-v1-en-US", page)
        self.assertNotIn('name="robots"', page)


if __name__ == "__main__":
    unittest.main(verbosity=2)
