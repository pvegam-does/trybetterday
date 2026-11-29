#!/usr/bin/env python3
"""Check draft isolation, optional modules, output links, and local HTTP routes."""

import argparse
from contextlib import redirect_stdout
from copy import deepcopy
import importlib.util
from io import StringIO
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import unquote, urlsplit
from urllib.request import urlopen
from urllib.robotparser import RobotFileParser
from xml.etree.ElementTree import fromstring

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("editorial", ROOT / "scripts/build-editorial.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = []
        self.ids = set()
        self.h1s = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "h1":
            self.h1s += 1
        if "id" in attrs:
            assert attrs["id"] not in self.ids, f"Duplicate id: {attrs['id']}"
            self.ids.add(attrs["id"])
        key = "href" if tag == "a" or (tag == "link" and attrs.get("rel") in {"icon", "stylesheet"}) else "src" if tag in {"img", "script"} else None
        if key and key in attrs:
            self.paths.append(attrs[key])


class Head(HTMLParser):
    """Inspect emitted metadata and parse JSON-LD as a crawler would receive it."""

    def __init__(self, html):
        super().__init__()
        self.canonicals = []
        self.metas = {}
        self.structured = []
        self.json_text = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "link" and attrs.get("rel") == "canonical":
            self.canonicals.append(attrs["href"])
        if tag == "meta":
            key = attrs.get("name") or attrs.get("property")
            assert key not in self.metas, f"Duplicate meta tag: {key}"
            self.metas[key] = attrs.get("content")
        if tag == "script" and attrs.get("type") == "application/ld+json":
            self.json_text = ''

    def handle_data(self, text):
        if self.json_text is not None:
            self.json_text += text

    def handle_endtag(self, tag):
        if tag == "script" and self.json_text is not None:
            self.structured.append(json.loads(self.json_text))
            self.json_text = None


def audit_links(directory):
    count = 0
    for file in directory.rglob("*.html"):
        parser = Links()
        parser.feed(file.read_text())
        assert parser.h1s == 1, f"Expected one h1: {file}"
        for link in parser.paths:
            parts = urlsplit(link)
            if parts.scheme or parts.netloc:
                continue
            if parts.path:
                target = (directory / unquote(parts.path).lstrip("/")) if parts.path.startswith("/") else file.parent / unquote(parts.path)
                if target.is_dir():
                    target = target / "index.html" if not target.with_suffix(".html").is_file() else target.with_suffix(".html")
                elif not target.suffix:
                    target = target.with_suffix(".html")
                assert target.is_file(), f"Broken local link in {file}: {link}"
            else:
                target = file
            if parts.fragment and target.suffix == ".html":
                target_parser = Links()
                target_parser.feed(target.read_text())
                assert parts.fragment in target_parser.ids, f"Missing anchor in {file}: {link}"
            count += 1
    return count


class EditorialChecks(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        for folder in ("public", "assets", "content/articles"):
            shutil.copytree(ROOT / folder, self.root / folder)
        build.ROOT = self.root
        build.CONTENT = self.root / "content/articles"
        # Keep these tests independent of local integrations and their approval state.
        for file in build.CONTENT.glob("*.json"):
            if file.name != "reflect-without-writing.json":
                file.unlink()
        self.sample_file = build.CONTENT / "reflect-without-writing.json"
        self.sample = json.loads(self.sample_file.read_text())

    def tearDown(self):
        build.ROOT, build.CONTENT = ROOT, ROOT / "content/articles"
        self.temp.cleanup()

    def generate(self, preview):
        with redirect_stdout(StringIO()):
            build.build(preview)
        return self.root / (".preview" if preview else "dist")

    def approve(self, slug="approved-fixture", **overrides):
        article = deepcopy(self.sample)
        article.update(status="approved", slug=slug, published="2026-11-20")
        article.update(overrides)
        (build.CONTENT / (slug + ".json")).write_text(json.dumps(article))
        return article

    def test_preview_contains_labeled_sample_and_noindex(self):
        output = self.generate(True)
        article = (output / "articles" / (self.sample["slug"] + ".html")).read_text()
        self.assertIn("Layout sample · Not published", article)
        self.assertIn('content="noindex, nofollow"', article)
        self.assertNotIn('class="byline"', article)
        self.assertNotIn('class="sources"', article)
        self.assertNotIn('class="related"', article)
        self.assertGreater(audit_links(output), 50)

    def test_release_excludes_samples_and_drafts(self):
        draft = deepcopy(self.sample)
        draft.update(status="draft", slug="draft-fixture")
        (build.CONTENT / "draft.json").write_text(json.dumps(draft))
        output = self.generate(False)
        self.assertEqual([f.name for f in (output / "articles").glob("*.html")], ["index.html"])
        self.assertNotIn(self.sample["title"], (output / "index.html").read_text())
        self.assertNotIn("/articles", (output / "sitemap.xml").read_text())

    def test_approved_content_gets_metadata_sources_and_real_related_only(self):
        second = self.approve("second-fixture", product_invitation=False)
        self.approve(author={"name": "Test author", "type": "Person"}, updated="2026-11-20",
            sources=[{"title": "Fixture reference", "url": "https://example.com/reference"}],
            related=[second["slug"], self.sample["slug"]])
        output = self.generate(False)
        article = (output / "articles/approved-fixture.html").read_text()
        self.assertIn('rel="canonical" href="https://www.trybetterday.com/articles/approved-fixture"', article)
        self.assertIn('"datePublished": "2026-11-20"', article)
        self.assertIn('class="sources"', article)
        self.assertIn('href="/articles/second-fixture"', article)
        self.assertNotIn('href="/articles/' + self.sample["slug"] + '"', article)
        self.assertNotIn('class="product-invitation"', (output / "articles/second-fixture.html").read_text())
        self.assertNotIn('name="robots"', article)
        self.assertGreater(audit_links(output), 50)

    def test_invalid_approval_does_not_produce_release(self):
        self.approve(published=None)
        with self.assertRaises(ValueError):
            self.generate(False)
        self.assertFalse((self.root / "dist").exists())

    def test_body_cannot_escape_content_directory(self):
        self.sample["body_file"] = "../../public/index.html"
        self.sample_file.write_text(json.dumps(self.sample))
        with self.assertRaises(ValueError):
            self.generate(True)

    def test_generation_preserves_original_source(self):
        before = {f.relative_to(self.root / "public"): f.read_bytes() for f in (self.root / "public").rglob("*") if f.is_file()}
        self.generate(True)
        self.generate(False)
        after = {f.relative_to(self.root / "public"): f.read_bytes() for f in (self.root / "public").rglob("*") if f.is_file()}
        self.assertEqual(before, after)

    def test_release_keeps_favicon_on_every_page(self):
        self.approve()
        output = self.generate(False)
        icon_path = Path("assets/favicon-betterday-192.png")
        self.assertEqual((output / icon_path).read_bytes(), (ROOT / "public" / icon_path).read_bytes())
        for file in output.rglob("*.html"):
            parser = Links()
            parser.feed(file.read_text())
            self.assertIn("/" + str(icon_path), parser.paths, file)
        self.assertGreater(audit_links(output), 50)

    def test_release_discovery_signals_and_sitemap_agree(self):
        self.approve()
        output = self.generate(False)
        sitemap = fromstring((output / "sitemap.xml").read_bytes())
        namespace = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        urls = [node.text for node in sitemap.findall("s:url/s:loc", namespace)]
        expected = {build.ORIGIN + path for path in
            ("/", "/questions", "/privacy", "/support", "/articles", "/articles/approved-fixture")}
        self.assertEqual(set(urls), expected)
        self.assertEqual(len(urls), len(expected))
        for url in urls:
            path = urlsplit(url).path
            file = output / ("index.html" if path == "/" else path.lstrip("/") + ".html")
            if not file.exists():
                file = output / path.lstrip("/") / "index.html"
            head = Head(file.read_text())
            self.assertEqual(head.canonicals, [url])
            self.assertEqual(head.metas["og:url"], url)
            self.assertEqual(head.metas["og:site_name"], "Betterday")
            self.assertEqual(head.metas["og:description"], head.metas["description"])
            self.assertNotIn("robots", head.metas)
            self.assertNotIn("{{", file.read_text())
        robots_text = (output / "robots.txt").read_text()
        robots = RobotFileParser()
        robots.parse(robots_text.splitlines())
        self.assertEqual(robots.site_maps(), [build.ORIGIN + "/sitemap.xml"])
        for agent in ("Googlebot", "bingbot", "OAI-SearchBot"):
            for url in urls:
                self.assertTrue(robots.can_fetch(agent, url), (agent, url))

    def test_home_identifies_website_app_and_store_without_invented_commercial_data(self):
        output = self.generate(False)
        html = (output / "index.html").read_text()
        graph = Head(html).structured[0]["@graph"]
        entities = {entity["@id"]: entity for entity in graph}
        website = entities[build.ORIGIN + "/#website"]
        page = entities[build.ORIGIN + "/#webpage"]
        app = entities[page["mainEntity"]["@id"]]
        self.assertEqual(website["@type"], "WebSite")
        self.assertEqual(website["url"], build.ORIGIN + "/")
        self.assertEqual(page["isPartOf"]["@id"], website["@id"])
        self.assertEqual(app["@type"], "MobileApplication")
        self.assertEqual(app["operatingSystem"], "iOS")
        self.assertIn("id6755939832", app["installUrl"])
        self.assertEqual(app["sameAs"], [app["installUrl"]])
        for field in ("offers", "aggregateRating", "review"):
            self.assertNotIn(field, app)
        self.assertIn("Betterday is a voice journal and daily reflection app for iPhone.", html.split('<body>')[1])

    def test_preview_has_no_production_discovery_signals(self):
        output = self.generate(True)
        for file in output.rglob("*.html"):
            head = Head(file.read_text())
            self.assertEqual(head.canonicals, [], file)
            self.assertEqual(head.structured, [], file)
            self.assertNotIn("og:url", head.metas, file)
            self.assertEqual(head.metas["robots"], "noindex, nofollow", file)
        sitemap = fromstring((output / "sitemap.xml").read_bytes())
        self.assertEqual(len(sitemap), 0)

    def test_legacy_help_consolidates_on_current_support(self):
        output = self.generate(False)
        help_html = (output / "help.html").read_text()
        self.assertEqual(help_html, (output / "support.html").read_text())
        self.assertEqual(Head(help_html).canonicals, [build.ORIGIN + "/support"])
        self.assertNotIn("trybetterday@gmail.com", help_html)
        self.assertNotIn(build.ORIGIN + "/help", (output / "sitemap.xml").read_text())
        config = json.loads((ROOT / "vercel.json").read_text())
        self.assertIn({"source": "/help", "destination": "/support", "permanent": True}, config["redirects"])

    def test_home_jsonld_cannot_close_its_script_with_source_metadata(self):
        dangerous = '</script><script>alert("example")</script>'
        data = build.home_structured_data(dangerous, 'A description with "quotes" & symbols.')
        head = Head(build.discovery_metadata(dangerous, 'A description with "quotes" & symbols.', '/', False, data))
        self.assertEqual(head.structured[0]["@graph"][1]["name"], dangerous)
        self.assertEqual(head.metas["og:title"], dangerous)

    def test_rebuild_preserves_running_servers_working_directory(self):
        output = self.generate(True)
        original_cwd = Path.cwd()
        try:
            os.chdir(output)
            self.generate(True)
            self.assertEqual(Path.cwd(), output.resolve())
        finally:
            os.chdir(original_cwd)

    def test_internal_docs_are_absent_from_preview_and_release(self):
        docs = self.root / "docs/articles"
        docs.mkdir(parents=True)
        (docs / "internal.md").write_text("INTERNAL_DOC_SENTINEL")
        (self.root / "README.md").write_text("INTERNAL_README_SENTINEL")
        for preview in (True, False):
            output = self.generate(preview)
            self.assertFalse((output / "docs").exists())
            self.assertFalse((output / "README.md").exists())
            self.assertEqual(list(output.rglob("*.md")), [])
            for file in output.rglob("*.html"):
                self.assertNotIn("INTERNAL_DOC_SENTINEL", file.read_text())
                self.assertNotIn("INTERNAL_README_SENTINEL", file.read_text())

    def test_documentation_in_public_fails_before_building(self):
        (self.root / "public/internal.md").write_text("Internal notes belong in docs/")
        for preview in (True, False):
            with self.assertRaisesRegex(ValueError, "out of public"):
                self.generate(preview)


def check_http(origin):
    for path in ("/", "/articles", "/articles/", "/articles/reflect-on-your-day-without-writing", "/questions", "/privacy", "/support", "/robots.txt", "/sitemap.xml", "/assets/editorial.css", "/assets/3d-betterday-sage.webp"):
        with urlopen(origin + path, timeout=10) as response:
            assert response.status == 200, path
            assert response.headers.get("X-Robots-Tag") == "noindex, nofollow", path
            if "Content-Type" in response.headers and "text/html" in response.headers["Content-Type"]:
                assert b'content="noindex' in response.read(), path
    for path in ("/articles/not-an-article", "/not-a-page"):
        try:
            urlopen(origin + path, timeout=10)
            raise AssertionError(f"Missing URL returned success: {path}")
        except HTTPError as error:
            assert error.code == 404, path
    print("HTTP checks passed: 11 routes/assets, preview headers, 2 genuine 404s.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", help="Also verify a running preview server")
    args = parser.parse_args()
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(EditorialChecks))
    if not result.wasSuccessful():
        raise SystemExit(1)
    if args.url:
        check_http(args.url.rstrip("/"))
