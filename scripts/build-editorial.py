#!/usr/bin/env python3
"""Generate static editorial pages without changing the currently deployed source.

Preview includes marked samples and explicitly enabled drafts. Release includes
only approved articles.
Uses the standard library; public/ remains the source for existing pages.
"""

import argparse
import hashlib
from datetime import date
from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import shutil
from xml.etree.ElementTree import Element, SubElement, tostring

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "https://www.trybetterday.com"
APP_STORE_URL = "https://apps.apple.com/app/id6755939832"
INDEXABLE_EXISTING = {"/", "/questions", "/privacy", "/support"}
TEMPLATES = ROOT / "templates/editorial"
CONTENT = ROOT / "content/articles"
NOTICE = '<p class="preview-notice"><strong>Local editorial preview.</strong> This is not the live website.</p>'
FAVICON_LINKS = '<link rel="icon" type="image/png" sizes="192x192" href="/assets/favicon-betterday-192.png">'


def template(name, **values):
    text = (TEMPLATES / name).read_text()
    return re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: values[m[1]], text)


def article_path(article):
    return "/articles/" + article["slug"]


class BodyCheck(HTMLParser):
    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag in {"script", "iframe", "style", "h1", "form"}:
            raise ValueError(f"Article body cannot contain <{tag}>")
        if any(key.startswith("on") for key in attributes):
            raise ValueError("Article body cannot contain event handlers")
        if tag == "img" and not all(key in attributes for key in ("alt", "width", "height")):
            raise ValueError("Article images need alt, width, and height")
        if tag == "a" and re.match(r"\s*(javascript|data):", attributes.get("href", ""), re.I):
            raise ValueError("Unsupported article link")


def load_articles(preview):
    articles, seen = [], set()
    records = [(file, json.loads(file.read_text())) for file in sorted(CONTENT.glob("*.json"))]
    replacements = {a["replaces_sample"] for _, a in records if preview and a.get("replaces_sample") and
        (a.get("status") == "approved" or (a.get("status") == "draft" and a.get("preview_enabled") is True))}
    for file, article in records:
        status = article.get("status")
        if status not in {"sample", "draft", "approved"}:
            raise ValueError(f"{file.name}: unknown editorial status")
        if status == "sample" and file.stem in replacements:
            continue
        # A draft needs an explicit local preview opt-in. Release still excludes it.
        if status != "approved" and not (preview and (status == "sample" or
                (status == "draft" and article.get("preview_enabled") is True))):
            continue
        slug = article.get("slug", "")
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug) or slug in seen:
            raise ValueError(f"{file.name}: invalid or duplicate slug")
        seen.add(slug)
        for field in ("title", "seo_title", "description"):
            if not isinstance(article.get(field), str) or not article[field].strip():
                raise ValueError(f"{file.name}: missing {field}")
        if article.get("language") != "en-US":
            raise ValueError("Only en-US is configured; decide translated routes before adding a language")
        if status == "approved" and not article.get("published"):
            raise ValueError(f"{file.name}: approved content needs its actual publication date")
        handoff = article.get("handoff")
        if status == "approved" and handoff and not handoff.get("release_approval_decision"):
            raise ValueError(f"{file.name}: handoff publication needs its explicit release approval decision")
        for key in ("published", "updated"):
            if article.get(key):
                date.fromisoformat(article[key])
        if article.get("updated") and (not article.get("published") or article["updated"] < article["published"]):
            raise ValueError(f"{file.name}: update date precedes publication")
        body_file = (CONTENT / article["body_file"]).resolve()
        if not body_file.is_relative_to(CONTENT.resolve()) or body_file.suffix != ".html":
            raise ValueError(f"{file.name}: body must be an HTML file inside content/articles")
        article["body"] = body_file.read_text()
        if handoff and hashlib.sha256(article["body"].encode()).hexdigest() != handoff["body_sha256"]:
            raise ValueError(f"{file.name}: integrated body differs from its recorded handoff conversion")
        BodyCheck().feed(article["body"])
        for source in article.get("sources", []):
            if not source.get("title") or not re.match(r"https?://", source.get("url", "")):
                raise ValueError(f"{file.name}: sources need a title and an HTTP(S) URL")
        author = article.get("author")
        if author and (not isinstance(author, dict) or not author.get("name")):
            raise ValueError(f"{file.name}: author needs a real name")
        if author and author.get("url") and not re.match(r"https?://|/(?!/)", author["url"]):
            raise ValueError(f"{file.name}: invalid author URL")
        if not isinstance(article.get("product_invitation", False), bool):
            raise ValueError(f"{file.name}: product_invitation must be true or false")
        articles.append(article)
    return sorted(articles, key=lambda a: a.get("published") or "", reverse=True)


def card(article):
    label = preview_label(article, "entry-label")
    return f'''<article class="article-entry">{label}
      <h3><a href="{article_path(article)}">{escape(article['title'])}</a></h3>
      <p>{escape(article['description'])}</p>
      <a class="read-link" href="{article_path(article)}" aria-label="Read: {escape(article['title'], quote=True)}">Read article</a>
    </article>'''


def preview_label(article, css_class):
    text = {"sample": "Layout sample · Not published", "draft": "Article preview · Publication pending"}.get(article["status"])
    return f'<p class="{css_class}">{text}</p>' if text else ""


def discovery_metadata(title, description, path, preview, structured=None, kind="website"):
    """Shared discovery signals for source pages and generated editorial pages."""
    head = ''
    if preview:
        head += '<meta name="robots" content="noindex, nofollow">'
    else:
        url = escape(ORIGIN + path, quote=True)
        head += f'<link rel="canonical" href="{url}">\n<meta property="og:url" content="{url}">'
    head += '\n<meta property="og:site_name" content="Betterday">\n<meta property="og:locale" content="en_US">'
    head += f'\n<meta property="og:title" content="{escape(title, quote=True)}">\n<meta property="og:description" content="{escape(description, quote=True)}">'
    head += f'\n<meta property="og:type" content="{kind}">'
    if structured and not preview:
        head += '\n<script type="application/ld+json">' + json.dumps(structured, ensure_ascii=False).replace("<", "\\u003c") + '</script>'
    return head


def metadata(title, description, path, preview, structured=None):
    title = ("Editorial preview — " if preview else "") + title
    head = f'<title>{escape(title)}</title>\n<meta name="description" content="{escape(description, quote=True)}">'
    return head + '\n' + discovery_metadata(title, description, path, preview, structured,
        kind="article" if structured else "website")


class SourceMetadata(HTMLParser):
    """Read the actual source title and description rather than duplicating them."""

    def __init__(self):
        super().__init__()
        self.in_title = False
        self.title = ''
        self.description = ''

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "title":
            self.in_title = True
        if tag == "meta" and attributes.get("name") == "description":
            self.description = attributes.get("content", '')

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, text):
        if self.in_title:
            self.title += text


def home_structured_data(title, description):
    # Describe the product and its official home. Do not invent ratings or prices
    # to qualify for Google's separate software-app rich result requirements.
    return {"@context": "https://schema.org", "@graph": [
        {"@type": "WebSite", "@id": ORIGIN + "/#website", "name": "Betterday",
         "url": ORIGIN + "/", "inLanguage": "en-US"},
        {"@type": "WebPage", "@id": ORIGIN + "/#webpage", "url": ORIGIN + "/",
         "name": title, "description": description, "inLanguage": "en-US",
         "isPartOf": {"@id": ORIGIN + "/#website"}, "mainEntity": {"@id": ORIGIN + "/#app"}},
        {"@type": "MobileApplication", "@id": ORIGIN + "/#app", "name": "Betterday",
         "url": ORIGIN + "/", "description": description, "operatingSystem": "iOS",
         "availableOnDevice": "iPhone", "applicationCategory": "LifestyleApplication",
         "installUrl": APP_STORE_URL, "sameAs": [APP_STORE_URL]},
    ]}


def page(content, head, preview, current="false"):
    return template("base.html", LANG="en-US", HEAD=head, PREVIEW=NOTICE if preview else "", CONTENT=content, ARTICLES_CURRENT=current)


def article_page(article, articles, preview):
    byline = []
    if author := article.get("author"):
        name = escape(author["name"])
        byline.append('By ' + (f'<a href="{escape(author["url"], quote=True)}">{name}</a>' if author.get("url") else name))
    for field, label in (("published", "Published"), ("updated", "Updated")):
        if value := article.get(field):
            pretty = date.fromisoformat(value).strftime("%B %d, %Y").replace(" 0", " ")
            byline.append(f'{label} <time datetime="{value}">{pretty}</time>')
    sources = ""
    if article.get("sources"):
        links = "".join(f'<li><a href="{escape(s["url"], quote=True)}">{escape(s["title"])}</a></li>' for s in article["sources"])
        sources = f'<section class="sources" aria-labelledby="sources-title"><h2 id="sources-title">Sources</h2><ul>{links}</ul></section>'
    # No fabricated recommendations: only explicit, available, approved targets.
    related = [a for a in articles if a["slug"] in article.get("related", []) and a["slug"] != article["slug"] and a["status"] == "approved"]
    related_html = ""
    if related:
        links = "".join(f'<li><a href="{article_path(a)}">{escape(a["title"])}</a></li>' for a in related[:3])
        related_html = f'<section class="related" aria-labelledby="related-title"><h2 id="related-title">Keep reading</h2><ul>{links}</ul></section>'
    product = ''
    if article.get("product_invitation"):
        product = '''<aside class="product-invitation" aria-labelledby="product-title">
          <h2 id="product-title">Prefer to reflect out loud?</h2>
          <p>Betterday is a daily voice reflection app. Get to know how it works and decide whether it fits your day.</p>
          <a href="/">Explore Betterday</a></aside>'''
    content = template("article.html", TITLE=escape(article["title"]), DESCRIPTION=escape(article.get("subtitle") or article["description"]),
        SAMPLE_LABEL=preview_label(article, "sample-label"),
        BYLINE='<div class="byline">' + ''.join(f'<span>{item}</span>' for item in byline) + '</div>' if byline else "",
        BODY=article["body"], SOURCES=sources, RELATED=related_html, PRODUCT=product)
    data = {"@context": "https://schema.org", "@type": "Article", "headline": article["title"],
        "description": article["description"], "inLanguage": article["language"],
        "isPartOf": {"@id": ORIGIN + "/#website"},
        "mainEntityOfPage": ORIGIN + article_path(article), "publisher": {"@type": "Organization", "name": "Betterday", "url": ORIGIN}}
    for field, prop in (("published", "datePublished"), ("updated", "dateModified")):
        if article.get(field):
            data[prop] = article[field]
    if author := article.get("author"):
        data["author"] = {"@type": author.get("type", "Person"), "name": author["name"]}
        if author.get("url"):
            data["author"]["url"] = author["url"]
    return page(content, metadata(article["seo_title"], article["description"], article_path(article), preview, data), preview)


def adapt_existing(html, path, articles, preview):
    # public/ is the deployed source; root-level legacy copies remain untouched.
    source = SourceMetadata()
    source.feed(html)
    if not source.title.strip() or not source.description.strip():
        raise ValueError(f"{path}: source page needs a title and description")
    structured = home_structured_data(source.title, source.description) if path == "/" else None
    head = discovery_metadata(source.title, source.description, path, preview, structured)
    html = html.replace('</head>', head + '\n</head>', 1)
    html = html.replace('</head>', '<link rel="stylesheet" href="/assets/editorial.css">\n</head>', 1)
    html = html.replace('</head>', FAVICON_LINKS + '\n</head>', 1)
    if preview:
        html = html.replace('<body>', '<body>' + NOTICE, 1)
    if articles:
        html = html.replace('<div class="nav-links">', '<div class="nav-links"><a href="/articles">Articles</a>', 1)
        html = html.replace('<div class="footer-links">', '<div class="footer-links"><a href="/articles">Articles</a>', 1)
    if path == "/":
        html = html.replace('<section class="hero"', '<main id="main"><section class="hero"', 1)
        html = html.replace('<footer>', '</main><footer>', 1)
        html = html.replace('<body>', '<body><a class="skip-link" href="#main">Skip to content</a>', 1)
        html = html.replace('class="mockup-image"', 'width="1040" height="1675" fetchpriority="high" class="mockup-image"')
        html = html.replace('src="/assets/3d-betterday-sage.png"', 'src="/assets/3d-betterday-sage.webp"')
        html = html.replace("this.src='/assets/3d-betterday%20sage.png'", "this.src='/assets/3d-betterday-sage.png'")
        html = html.replace('alt="Download on the App Store" />', 'alt="Download on the App Store" width="250" height="83" />')
        if articles:
            block = '''<section class="home-editorial" aria-labelledby="home-articles-title"><div>
              <p class="small-label">Articles from Betterday</p><h2 id="home-articles-title">A little room<br>for your day.</h2>
              <p class="editorial-copy">Ideas and practical ways to reflect on everyday life. Something to read, whether or not you use the app.</p>
              <a class="text-link" href="/articles">Explore the articles</a></div><div>''' + card(articles[0]) + '</div></section>'
            html = html.replace('<section class="not-section"', block + '<section class="not-section"', 1)
    return html


def build(preview):
    articles = load_articles(preview)
    documentation = [p for p in (ROOT / "public").rglob("*") if p.suffix.lower() in {".md", ".markdown"}]
    if documentation:
        raise ValueError("Move internal Markdown documentation out of public/: " + ", ".join(str(p.relative_to(ROOT)) for p in documentation))
    output = ROOT / (".preview" if preview else "dist")
    marker = output / ".editorial-generated"
    if output.exists():
        # Vercel may create the empty output directory before invoking the build.
        if not marker.exists() and any(output.iterdir()):
            raise ValueError(f"Refusing to overwrite {output} without its generator marker")
        # Retain the output directory itself: the local server runs with it as cwd.
        for child in output.iterdir():
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()
    shutil.copytree(ROOT / "public", output, dirs_exist_ok=True)
    marker.write_text("Generated by scripts/build-editorial.py\n")
    shutil.copyfile(ROOT / "assets/editorial.css", output / "assets/editorial.css")
    shutil.copyfile(ROOT / "assets/3d-betterday-sage.webp", output / "assets/3d-betterday-sage.webp")
    urls = []
    for file in sorted((ROOT / "public").glob("*.html")):
        path = "/" if file.stem == "index" else "/" + file.stem
        # /help was an outdated beta guide with a different contact address.
        # Vercel redirects it; other static servers get the current support page
        # and its canonical URL instead of conflicting product information.
        source_file = ROOT / "public/support.html" if path == "/help" else file
        canonical_path = "/support" if path == "/help" else path
        (output / file.name).write_text(adapt_existing(source_file.read_text(), canonical_path, articles, preview))
        if path in INDEXABLE_EXISTING:
            urls.append(path)
    content = template("index.html", LIST_LABEL="A first read" if len(articles) == 1 else "Browse the articles",
        ARTICLES="".join(card(a) for a in articles) or '<p class="empty-state">There aren’t any published articles here yet. Come back when there’s something to read.</p>')
    (output / "articles").mkdir(exist_ok=True)
    (output / "articles/index.html").write_text(page(content, metadata("Articles on everyday reflection | Betterday", "Ideas and practical ways to reflect on everyday life, from Betterday.", "/articles", preview), preview, "page"))
    for article in articles:
        (output / "articles" / (article["slug"] + ".html")).write_text(article_page(article, articles, preview))
        urls.append(article_path(article))
    if articles:
        urls.append("/articles")
    elif not preview:
        # An empty editorial index is kept out of search and the public navigation.
        file = output / "articles/index.html"
        file.write_text(file.read_text().replace('</head>', '<meta name="robots" content="noindex">\n</head>'))
    root = Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    for path in ([] if preview else urls):
        node = SubElement(root, "url")
        SubElement(node, "loc").text = ORIGIN + path
        article = next((a for a in articles if article_path(a) == path), None)
        if article:
            SubElement(node, "lastmod").text = article.get("updated") or article["published"]
    (output / "sitemap.xml").write_bytes(tostring(root, encoding="utf-8", xml_declaration=True))
    # Do not block preview crawling: crawlers need access to read its noindex.
    robots = "User-agent: *\nAllow: /\n"
    if not preview:
        robots += f"\nSitemap: {ORIGIN}/sitemap.xml\n"
    (output / "robots.txt").write_text(robots)
    if preview:
        (output / "_headers").write_text("/*\n  X-Robots-Tag: noindex, nofollow\n")
    print(f"{'Preview' if preview else 'Release'} built: {output}")
    print(f"Articles: {len(articles)} ({sum(a['status'] == 'sample' for a in articles)} layout samples)")
    print("public/ and the live website were not modified.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("preview", "release"), default="preview")
    args = parser.parse_args()
    try:
        build(args.mode == "preview")
    except (ValueError, KeyError, OSError) as error:
        parser.exit(1, f"Build failed: {error}\n")
