"""Find one official press image per show: the image the venue's own show page publishes for link previews.

For each show that has its own page (not just the venue's general listings page), read the page's
og:image / twitter:image tag. The image stays on the venue's server; the site links to it and credits
the venue. Results go to data/images.json. Shows we can't get an image for fall back to a designed tile.

Usage: python -m scanner.images [--refresh]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
from urllib.parse import urljoin, urlparse

import yaml
from bs4 import BeautifulSoup

from .fetch import FetchError, fetch_html

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SKIP_WORDS = ("logo", "favicon", "placeholder", "default", "share-image", "social-share", "og-default")


def candidate(html: str, base: str) -> str | None:
    soup = BeautifulSoup(html, "lxml")
    for attrs in ({"property": "og:image"}, {"property": "og:image:url"}, {"name": "twitter:image"},
                  {"name": "twitter:image:src"}):
        tag = soup.find("meta", attrs=attrs)
        if tag and tag.get("content"):
            url = urljoin(base, tag["content"].strip())
            low = url.lower()
            if url.startswith("https://") and not low.endswith(".svg") and not any(w in low for w in SKIP_WORDS):
                return url
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="look again for shows that had no image")
    args = ap.parse_args()

    venues = {v["id"]: v for v in yaml.safe_load((ROOT / "venues.yaml").read_text())}
    listing_pages = {u.rstrip("/") for v in venues.values() for u in v.get("urls", [])}
    labels = json.loads((DATA / "labels.json").read_text()) if (DATA / "labels.json").exists() else {}
    shows = json.loads((DATA / "shows.json").read_text()).get("shows", [])
    shows += json.loads((DATA / "web_shows.json").read_text()) if (DATA / "web_shows.json").exists() else []
    path = DATA / "images.json"
    images = json.loads(path.read_text()) if path.exists() else {}

    today = dt.date.today().isoformat()
    found = tried = 0
    for s in shows:
        sid = s.get("id") or f"{s['venue_id']}--{s.get('key', '')}"
        lab = labels.get(sid, {})
        if lab.get("hide") or (s.get("end_date") or "9999") < today:
            continue
        prev = images.get(sid)
        if prev and (prev.get("image") or not args.refresh):
            continue
        url = lab.get("url") or s.get("url") or ""
        if not url.startswith("http") or url.rstrip("/") in listing_pages or urlparse(url).path in ("", "/"):
            images[sid] = {"image": None, "reason": "no show page", "checked": today}
            continue
        tried += 1
        try:
            img = candidate(fetch_html(url, retries=1), url)
        except FetchError as e:
            images[sid] = {"image": None, "reason": str(e), "checked": today}
            continue
        venue = venues.get(s["venue_id"], {}).get("name", "the venue")
        images[sid] = {"image": img, "credit": f"Courtesy {venue}" if img else None, "source": url, "checked": today}
        found += bool(img)
        print(f"{'✓' if img else '·'} {sid}", flush=True)

    path.write_text(json.dumps(images, indent=1, ensure_ascii=False))
    print(f"Checked {tried} show pages, found {found} images; {sum(1 for v in images.values() if v.get('image'))} total.")


if __name__ == "__main__":
    main()
