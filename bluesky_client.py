#!/usr/bin/env python3
"""
bluesky_client.py  -  Share published articles on Bluesky with a link card.

.env settings (never in git):
    BSKY_HANDLE=hopes--dreams.bsky.social
    BSKY_APP_PASSWORD=xxxx-xxxx-xxxx-xxxx     (an APP password, not the account login)
    BSKY_ENABLED=true                         (anything else = dry run, nothing is sent)

By hand, from the repo folder:
    python3 bluesky_client.py            show what the newest article's post would look like
    python3 bluesky_client.py --login    check the handle + app password, post nothing
    python3 bluesky_client.py --post     really post the newest article
"""
import datetime
import io
import json
import os
import re
import sys

import requests

from generate_feed import BASE, ROOT, blocked, summary

API = os.getenv("BSKY_API", "https://bsky.social/xrpc")
LOG = os.path.join(ROOT, "bsky_posted.json")
TAGS = ("biohacking", "nootropics", "neuroscience")
MAX_CHARS = 300          # Bluesky's post limit
MAX_THUMB = 950_000      # card images must stay under 1 MB
MAKING_BODY = re.compile(r"reductive amination|borohydride|synthesi[sz]ing\s+(?:n,n-)?(?:dmt|dimethyltryptamine)", re.I)


def enabled():
    return os.getenv("BSKY_ENABLED", "").strip().lower() == "true"


def _posted():
    try:
        with open(LOG, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _remember(href, uri):
    done = _posted()
    done[href] = uri
    tmp = LOG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(done, f, indent=1)
    os.replace(tmp, LOG)


def compose(title, blurb):
    """Post text + clickable hashtags. Facet positions are UTF-8 byte offsets."""
    tags = " ".join("#" + t for t in TAGS)
    room = MAX_CHARS - len(title) - len(tags) - 4
    if len(blurb) > room:
        cut = blurb[:max(room - 3, 0)]
        end = cut.rfind(". ")
        blurb = cut[:end + 1] if end > 60 else cut.rsplit(" ", 1)[0].rstrip(",;:. ") + "..."
    if room < 40:
        blurb = ""
    text = "\n\n".join(p for p in (title, blurb, tags) if p)
    facets, at = [], len(text.encode()) - len(tags.encode())
    for t in TAGS:
        size = len(t) + 1
        facets.append({"index": {"byteStart": at, "byteEnd": at + size},
                       "features": [{"$type": "app.bsky.richtext.facet#tag", "tag": t}]})
        at += size + 1
    return text, facets


def thumbnail(path):
    """JPEG bytes for the link card, or None. A bad image never stops a post."""
    try:
        from PIL import Image
        im = Image.open(path).convert("RGB")
        im.thumbnail((1200, 1200))
        for q in (85, 70, 55, 40):
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=q)
            if buf.tell() <= MAX_THUMB:
                return buf.getvalue()
    except Exception as e:
        print(f"[BSKY] no thumbnail: {e}")
    return None


def login():
    handle, pw = os.getenv("BSKY_HANDLE", "").strip().lstrip("@"), os.getenv("BSKY_APP_PASSWORD", "").strip()
    if not handle or not pw:
        raise RuntimeError("BSKY_HANDLE or BSKY_APP_PASSWORD missing from .env")
    r = requests.post(f"{API}/com.atproto.server.createSession",
                      json={"identifier": handle, "password": pw}, timeout=20)
    if r.status_code != 200:
        raise RuntimeError(f"login failed: HTTP {r.status_code} {r.json().get('error', '') if r.content else ''}")
    s = r.json()
    return s["did"], {"Authorization": "Bearer " + s["accessJwt"]}


def share(entry, force=False):
    """Post one transmissions.json entry. Returns the post uri, or None if skipped / dry run."""
    href, title = entry["href"], entry["title"].strip()
    path = os.path.join(ROOT, href)
    with open(path, encoding="utf-8") as f:
        page = f.read()
    if blocked(title) or (MAKING_BODY.search(page) and re.search(r"dmt|tryptamine", title, re.I)):
        print(f"[BSKY] skipped, drug-making topic: {title}")
        return None
    if href in _posted():
        print(f"[BSKY] already shared: {title}")
        return None
    blurb = summary(path, title)
    text, facets = compose(title, blurb)
    if not (enabled() or force):
        print(f"[BSKY] DRY RUN, nothing sent ({len(text)}/{MAX_CHARS} chars)\n{'-' * 50}\n{text}\n"
              f"{'-' * 50}\ncard: {BASE}/{href}\nimage: {entry.get('image_url')}")
        return None
    did, auth = login()
    card = {"uri": f"{BASE}/{href}", "title": title, "description": blurb}
    img = thumbnail(os.path.join(ROOT, entry.get("image_url") or ""))
    if img:
        r = requests.post(f"{API}/com.atproto.repo.uploadBlob", data=img, timeout=60,
                          headers={**auth, "Content-Type": "image/jpeg"})
        if r.status_code == 200:
            card["thumb"] = r.json()["blob"]
        else:
            print(f"[BSKY] image upload failed (HTTP {r.status_code}), posting without it")
    record = {"$type": "app.bsky.feed.post", "text": text, "facets": facets, "langs": ["en"],
              "createdAt": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
              "embed": {"$type": "app.bsky.embed.external", "external": card}}
    r = requests.post(f"{API}/com.atproto.repo.createRecord", headers=auth, timeout=30,
                      json={"repo": did, "collection": "app.bsky.feed.post", "record": record})
    if r.status_code != 200:
        raise RuntimeError(f"post failed: HTTP {r.status_code} {r.text[:200]}")
    uri = r.json()["uri"]
    _remember(href, uri)
    print(f"[BSKY] posted: https://bsky.app/profile/{did}/post/{uri.rsplit('/', 1)[-1]}")
    return uri


def share_file(filename, title):
    """Called by bot.py right after an article is live."""
    href = f"articles/{filename}"
    with open(os.path.join(ROOT, "transmissions.json"), encoding="utf-8") as f:
        entry = next((t for t in json.load(f) if t.get("href") == href), {"href": href, "title": title})
    return share(entry)


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv(os.path.join(ROOT, ".env"))
    if "--login" in sys.argv:
        print("login OK:", login()[0])
    else:
        with open(os.path.join(ROOT, "transmissions.json"), encoding="utf-8") as f:
            newest = json.load(f)[0]
        if "--post" in sys.argv:
            share(newest, force=True)
        else:
            os.environ["BSKY_ENABLED"] = "false"
            share(newest)
