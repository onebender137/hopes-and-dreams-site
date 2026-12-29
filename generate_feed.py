#!/usr/bin/env python3
"""
generate_feed.py  -  Build feed.xml (RSS 2.0) for hopes-and-dreams.ca

Reads transmissions.json (the published list, newest first) and writes the latest
articles to feed.xml. Safe to run any time:
  - an article keeps the pubDate it first got, so readers never see it as new twice
  - the XML is parse-checked before it replaces the old feed
  - "how to make a controlled drug" pieces stay on the site but out of the feed,
    because the feed is what gets pushed to social networks

Run from anywhere:  python3 generate_feed.py
"""
import datetime
import html
import json
import mimetypes
import os
import re
import sys
import xml.etree.ElementTree as ET
from email.utils import format_datetime
from urllib.parse import quote

BASE = "https://hopes-and-dreams.ca"
ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "transmissions.json")
OUT = os.path.join(ROOT, "feed.xml")
LIMIT = 30
ATOM = "http://www.w3.org/2005/Atom"
UTC = datetime.timezone.utc

DRUG = re.compile(r"\b(5-meo|dmt|lsd|mdma|mescaline|psilocyb?in|ketamine|ghb|amphetamine|methamphetamine|cocaine|heroin|fentanyl|dimethyltryptamine)\b", re.I)
MAKING = re.compile(r"\b(synthesis|synthesi[sz]ing|reductive amination|extraction|extracting|manufactur\w*)\b", re.I)


def blocked(title):
    return bool(DRUG.search(title) and MAKING.search(title))


def summary(path, title):
    """First real paragraph of the article body, trimmed at a sentence or word."""
    try:
        with open(path, encoding="utf-8") as f:
            page = f.read()
    except OSError:
        return title
    body = page.split("</h1>", 1)[-1]
    for p in re.findall(r"<p\b[^>]*>(.*?)</p>", body, re.S | re.I):
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", p))).strip()
        text = re.sub(r"\s+([,.;:!?])", r"\1", text)
        if len(text) < 80:
            continue
        if len(text) <= 300:
            return text
        cut = text[:300]
        end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        return cut[:end + 1] if end > 120 else cut.rsplit(" ", 1)[0].rstrip(",;:") + "..."
    return title


def old_dates():
    """guid -> pubDate from the current feed, so dates never move."""
    try:
        root = ET.parse(OUT).getroot()
    except (OSError, ET.ParseError):
        return {}
    return {i.findtext("guid"): i.findtext("pubDate") for i in root.iter("item")}


def build():
    with open(SRC, encoding="utf-8") as f:
        entries = json.load(f)
    known, now = old_dates(), datetime.datetime.now(UTC).replace(microsecond=0)
    ET.register_namespace("atom", ATOM)
    rss = ET.Element("rss", version="2.0")
    ch = ET.SubElement(rss, "channel")
    for tag, val in (("title", "Hopes and Dreams"), ("link", BASE + "/"),
                     ("description", "Biohacking, nootropics and neuroscience intel from Hopes and Dreams."),
                     ("language", "en-ca")):
        ET.SubElement(ch, tag).text = val
    ET.SubElement(ch, f"{{{ATOM}}}link", href=BASE + "/feed.xml", rel="self", type="application/rss+xml")

    count = 0
    for n, e in enumerate(entries):
        if count >= LIMIT:
            break
        href, title = e.get("href", ""), html.unescape(e.get("title", "")).strip()
        path = os.path.join(ROOT, href)
        if not href or not title or not os.path.isfile(path) or blocked(title):
            continue
        url = f"{BASE}/{quote(href)}"
        day = datetime.datetime.strptime(e["date"], "%Y-%m-%d").replace(tzinfo=UTC)
        # first sighting: "now" if it was just published, else a fixed time that keeps list order
        fresh = known and n == 0 and (now - day).total_seconds() < 36 * 3600
        when = now if fresh else day + datetime.timedelta(hours=20, minutes=-n)
        item = ET.SubElement(ch, "item")
        ET.SubElement(item, "title").text = title
        ET.SubElement(item, "link").text = url
        ET.SubElement(item, "guid", isPermaLink="true").text = url
        ET.SubElement(item, "pubDate").text = known.get(url) or format_datetime(min(when, now))
        ET.SubElement(item, "description").text = summary(path, title)
        img = e.get("image_url") or ""
        ipath = os.path.join(ROOT, img)
        if img and os.path.isfile(ipath):
            ET.SubElement(item, "enclosure", url=f"{BASE}/{quote(img)}", length=str(os.path.getsize(ipath)),
                          type=mimetypes.guess_type(img)[0] or "image/jpeg")
        count += 1
    if not count:
        sys.exit("ABORT: no articles found, feed.xml untouched")
    ET.indent(rss)
    data = ET.tostring(rss, encoding="utf-8", xml_declaration=True)
    ET.fromstring(data)
    tmp = OUT + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data + b"\n")
    os.replace(tmp, OUT)
    print(f"feed.xml: {count} articles")


if __name__ == "__main__":
    build()
