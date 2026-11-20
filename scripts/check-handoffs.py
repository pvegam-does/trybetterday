#!/usr/bin/env python3
"""Check exact intake, repeatability, checksum failure, and immutable revisions."""

import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("receive_handoff", ROOT / "scripts/receive-article-handoff.py")
receiver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(receiver)


class IntakeChecks(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "outgoing/test-topic"
        self.storage = self.root / "web/docs/articles/handoffs"
        self.package = self.source / "v1/en-US"
        self.write_package(self.package, "delivery-1")

    def tearDown(self):
        self.temp.cleanup()

    def write_package(self, folder, delivery):
        folder.mkdir(parents=True)
        payloads = {"article.md": b"# Approved prose\n", "metadata.md": b"Proposed metadata\n"}
        for name, data in payloads.items():
            (folder / name).write_bytes(data)
        manifest = f"**contract_version:** 1.0\n**delivery_id:** {delivery}\n**content_id:** test-topic\n**locale:** en-US\n"
        for name, data in payloads.items():
            manifest += f"| [{name}]({name}) | Payload | {receiver.sha256(data)} |\n"
        (folder / "delivery-manifest.md").write_text(manifest)
        (folder.parent / "next-steps.md").write_text("Context preserved, not published\n")

    def test_exact_copy_and_idempotent_receipt(self):
        path, created = receiver.receive(self.source, self.storage)
        self.assertTrue(created)
        receipt_bytes = path.read_bytes()
        self.assertEqual(receiver.snapshot(self.source), receiver.snapshot(self.storage / "incoming/test-topic"))
        second, created = receiver.receive(self.source, self.storage)
        self.assertFalse(created)
        self.assertEqual(path, second)
        self.assertEqual(receipt_bytes, second.read_bytes())
        receipt = json.loads(receipt_bytes)
        self.assertFalse(receipt["publication_receipt"])
        self.assertEqual(receipt["integration"], "not-started")

    def test_bad_checksum_writes_nothing(self):
        (self.package / "article.md").write_text("Changed prose")
        with self.assertRaisesRegex(ValueError, "checksum"):
            receiver.receive(self.source, self.storage)
        self.assertFalse(self.storage.exists())

    def test_changed_context_does_not_overwrite_received_version(self):
        receiver.receive(self.source, self.storage)
        (self.package.parent / "next-steps.md").write_text("Changed context")
        with self.assertRaisesRegex(ValueError, "Existing revision differs"):
            receiver.receive(self.source, self.storage)
        self.assertEqual((self.storage / "incoming/test-topic/v1/next-steps.md").read_text(), "Context preserved, not published\n")

    def test_new_revision_can_be_appended(self):
        receiver.receive(self.source, self.storage)
        self.write_package(self.source / "v2/en-US", "delivery-2")
        receiver.receive(self.source, self.storage)
        self.assertEqual(receiver.snapshot(self.source), receiver.snapshot(self.storage / "incoming/test-topic"))

    def test_duplicate_delivery_id_cannot_be_reused_for_a_revision(self):
        receiver.receive(self.source, self.storage)
        self.write_package(self.source / "v2/en-US", "delivery-1")
        with self.assertRaisesRegex(ValueError, "Duplicate delivery_id"):
            receiver.receive(self.source, self.storage)
        self.assertFalse((self.storage / "incoming/test-topic/v2").exists())

    def test_language_folder_must_match_manifest(self):
        self.package.rename(self.package.with_name("es-ES"))
        with self.assertRaisesRegex(ValueError, "locale"):
            receiver.receive(self.source, self.storage)

    def test_finder_metadata_does_not_create_a_new_delivery(self):
        finder = self.package.parent / ".DS_Store"
        finder.write_bytes(b"Finder state 1")
        receipt, _ = receiver.receive(self.source, self.storage)
        finder.write_bytes(b"Finder state 2")
        repeated, created = receiver.receive(self.source, self.storage)
        self.assertEqual(receipt, repeated)
        self.assertFalse(created)
        self.assertFalse((self.storage / "incoming/test-topic/v1/.DS_Store").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
