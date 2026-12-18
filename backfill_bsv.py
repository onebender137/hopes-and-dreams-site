#!/usr/bin/env python3
"""Backfill: re-anchor the placeholder (local-/bsv-) articles to REAL BSV txids.
Runs in the bot's venv + site dir. Reuses the bot's token-aware _anchor_article,
then replaces the existing FRESH ON CHAIN badge line with the real txid."""
import os, sys, json, re, time

SITE = os.path.expanduser("~/hopes-and-dreams/hopes-and-dreams-site")
os.chdir(SITE)
sys.path.insert(0, SITE)
try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

from bot import HopesAndDreamsBot

bot = HopesAndDreamsBot.__new__(HopesAndDreamsBot)  # bypass __init__ (no FB/TG side effects)

MANIFEST = "anchored_articles.json"
store = json.load(open(MANIFEST))
placeholders = {k: v for k, v in store.items()
                if str(v.get("txid", "")).startswith(("local-", "bsv-"))}
print("placeholders to re-anchor: %d" % len(placeholders), flush=True)

BADGE_RE = re.compile(r'\[FRESH ON CHAIN: <a href="https://bananablocks\.com/tx/[^"]*"[^>]*>[^<]*</a> \]')
ok, fail = 0, []
for filename, meta in placeholders.items():
    url = meta.get("url", "https://hopes-and-dreams.ca/articles/" + filename)
    title = meta.get("title", filename)
    art_path = "articles/" + filename
    if not os.path.exists(art_path):
        fail.append((filename, "missing file")); continue
    try:
        txid = bot._anchor_article(art_path, title, url)
    except Exception as e:
        fail.append((filename, "anchor error: %s" % e)); continue
    if txid and re.fullmatch(r"[0-9a-f]{64}", txid):
        html = open(art_path).read()
        new_line = ('[FRESH ON CHAIN: <a href="https://bananablocks.com/tx/%s" '
                    'style="color:#c9a227;text-decoration:none;border-bottom:1px dotted #c9a22744;">%s</a> ]'
                    % (txid, txid[:16] + "..."))
        html2, n = BADGE_RE.subn(new_line, html, count=1)
        if n == 0:
            bot._inject_bsv_badge(art_path, txid)
        else:
            open(art_path, "w").write(html2)
        store[filename]["txid"] = txid
        store[filename]["anchored_at"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
        ok += 1
        print("  OK %s -> %s" % (filename[:42], txid[:16]), flush=True)
        time.sleep(0.4)
    else:
        fail.append((filename, "no real txid: %s" % txid))

json.dump(store, open(MANIFEST, "w"), indent=2)
print("\n=== BACKFILL DONE: %d re-anchored, %d failed ===" % (ok, len(fail)), flush=True)
for f, r in fail:
    print("  FAIL %s: %s" % (f[:42], r), flush=True)
