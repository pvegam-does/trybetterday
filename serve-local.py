#!/usr/bin/env python3
"""Serve the static site locally with Vercel-style clean URLs."""

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit
import argparse
import os


class CleanUrlHandler(SimpleHTTPRequestHandler):
    noindex = False

    def end_headers(self):
        if self.noindex:
            self.send_header("X-Robots-Tag", "noindex, nofollow")
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def translate_path(self, path):
        parsed_path = urlsplit(path).path
        translated = super().translate_path(path)

        if Path(parsed_path).suffix:
            return translated

        clean_path = unquote(parsed_path).strip("/")
        html_path = Path(os.getcwd(), f"{clean_path}.html")

        if clean_path and html_path.resolve().is_relative_to(Path.cwd()) and html_path.is_file():
            return str(html_path)

        index_path = Path(translated) / "index.html"
        if index_path.is_file():
            return str(index_path)

        return translated


def main():
    parser = argparse.ArgumentParser(description="Serve public/ with clean URL support.")
    parser.add_argument("--port", type=int, default=4174)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--directory", default="public")
    parser.add_argument("--noindex", action="store_true", help="Mark every local response as a non-indexable preview")
    args = parser.parse_args()

    os.chdir(args.directory)
    CleanUrlHandler.noindex = args.noindex
    server = ThreadingHTTPServer((args.host, args.port), CleanUrlHandler)
    print(f"Serving {args.directory}/ at http://{args.host}:{args.port}/")
    server.serve_forever()


if __name__ == "__main__":
    main()
