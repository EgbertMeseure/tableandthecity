#!/usr/bin/env python3
"""Submit canonical URLs from sitemap.xml to IndexNow (Bing / Yandex / etc.).
Defaults to --dry-run. Run with --submit ONLY after the preview branch is merged and live on www.tableandthecity.com.
"""
import json
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOST = "www.tableandthecity.com"
KEY = "7c4e9a2b1f8d6035a9c2e4b7d108f3a6"
KEY_LOCATION = f"https://{HOST}/{KEY}.txt"


def main():
    tree = ET.parse(ROOT / "sitemap.xml")
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    urls = [el.text.strip() for el in tree.findall(".//s:loc", ns) if el.text]
    if "--submit" not in sys.argv:
        print(f"[dry-run] Would submit {len(urls)} URLs to IndexNow for {HOST} (key={KEY_LOCATION})")
        print("First 5:", urls[:5])
        print("Pass --submit ONLY after changes are live on https://www.tableandthecity.com/")
        return
    # IndexNow accepts up to 10,000 URLs per POST
    payload = json.dumps({
        "host": HOST,
        "key": KEY,
        "keyLocation": KEY_LOCATION,
        "urlList": urls[:10000],
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://api.indexnow.org/indexnow",
        data=payload,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        print(f"IndexNow HTTP {resp.status}: submitted {len(urls[:10000])} URLs")


if __name__ == "__main__":
    main()
