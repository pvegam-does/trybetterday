"""Deterministic conversion of the editorial Markdown subset used by this handoff.

Accepts a single H1, paragraphs, H2/H3 and blockquotes. Other syntax is rejected
for explicit review rather than silently losing formatting or changing prose.
"""

from html import escape
import re


def convert_article(source):
    chunks = re.split(r"\n[ \t]*\n", source.strip())
    if not chunks or not re.fullmatch(r"# [^\n]+", chunks[0]):
        raise ValueError("Article must start with one standalone H1")
    title = chunks.pop(0)[2:]
    blocks, rendered = [], []
    if chunks and (subtitle := re.fullmatch(r"\*([^*\n]+)\*", chunks[0])):
        blocks.append({"tag": "subtitle", "text": subtitle[1]})
        chunks.pop(0)
    for chunk in chunks:
        lines = chunk.splitlines()
        heading = re.fullmatch(r"(#{2,3}) (.+)", chunk)
        if heading:
            tag, text = "h" + str(len(heading[1])), heading[2]
        elif all(line.startswith("> ") for line in lines):
            tag, text = "blockquote", " ".join(line[2:] for line in lines)
        else:
            if any(re.match(r"\s*(?:#|>|[-+*] |\d+[.)] |```|~~~|\|)", line) for line in lines):
                raise ValueError("Unsupported Markdown block; review conversion before integrating")
            tag, text = "p", " ".join(lines)
        if re.search(r"[*`\[\]<>]|(?:^|\s)_[^\s]", text):
            raise ValueError("Inline formatting/HTML is not supported by this converter; review it explicitly")
        blocks.append({"tag": tag, "text": text})
        safe = escape(text, quote=False)
        if tag == "blockquote":
            rendered.append(f"<blockquote><p>{safe}</p></blockquote>")
        else:
            first_body_block = not any(block["tag"] in {"p", "h2", "h3", "blockquote"} for block in blocks[:-1])
            intro = ' class="article-intro"' if first_body_block and tag == "p" else ""
            rendered.append(f"<{tag}{intro}>{safe}</{tag}>")
    if not blocks:
        raise ValueError("Article body is empty")
    return title, "\n".join(rendered) + "\n", blocks
