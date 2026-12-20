#!/usr/bin/env python3
"""Backfill 4: anchor articles missing from the manifest OR stuck on a local-/bsv-
placeholder. On each 400 (no available UTXO) it calls /api/clear-reservations to
release stale UTXO reservations + waits 45s, so it keeps pace with BSV confirmation.
Most-recent first. Idempotent: skips articles already real in the manifest."""
import os, sys, json, re, time, urllib.request

SITE = os.path.expanduser("~/hopes-and-dreams/hopes-and-dreams-site")
os.chdir(SITE); sys.path.insert(0, SITE)
try:
    from dotenv import load_dotenv; load_dotenv()
except Exception:
    pass
from bot import HopesAndDreamsBot
bot = HopesAndDreamsBot.__new__(HopesAndDreamsBot)

API_URL = os.environ.get("DSDA_API_URL", "https://api.ds-da.ca")
SECRET = os.environ.get("HOPES_BOT_SECRET", "")

def clear_reservations():
    try:
        req = urllib.request.Request(API_URL + "/api/clear-reservations", data=b"{}",
            headers={"Content-Type": "application/json", "X-Hopes-Bot": SECRET}, method="POST")
        urllib.request.urlopen(req, timeout=30)
    except Exception:
        pass

MANIFEST = "anchored_articles.json"
store = json.load(open(MANIFEST))
inmanifest = set(store.keys())
allarts = [f for f in os.listdir("articles") if re.fullmatch(r"2026-.*\.html", f)]
todo = [a for a in allarts
        if a not in inmanifest
        or str(store.get(a, {}).get("txid", "")).startswith(("local-", "bsv-"))]
todo.sort(reverse=True)  # most recent first
print("to anchor (missing + local placeholders): %d" % len(todo), flush=True)

ok, fail = 0, []
for filename in todo:
    art_path = "articles/" + filename
    html = open(art_path).read()
    m = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S)
    title = re.sub(r"<[^>]+>", "", m.group(1)).strip()[:60] if m else filename
    url = "https://hopes-and-dreams.ca/articles/" + filename
    txid = None
    for attempt in range(16):
        txid = bot._anchor_article(art_path, title, url)
        if txid and re.fullmatch(r"[0-9a-f]{64}", txid):
            break
        clear_reservations()  # release stale UTXO reservations
        time.sleep(180)
    if txid and re.fullmatch(r"[0-9a-f]{64}", txid):
        bot._inject_bsv_badge(art_path, txid)
        ok += 1
        print("  OK %s -> %s" % (filename[:46], txid[:16]), flush=True)
    else:
        fail.append((filename, "no real txid after 16 tries"))
        print("  FAIL %s (gave up)" % filename[:46], flush=True)
    time.sleep(0.4)

# manifest handled by _store_anchor; no final dump
print("\n=== BACKFILL4 DONE: %d anchored, %d failed ===" % (ok, len(fail)), flush=True)
for f, r in fail[:20]:
    print("  FAIL %s: %s" % (f[:46], r), flush=True)
