#!/usr/bin/env python3
"""
polkahole_fb_queue.py — queue a Facebook post for every Polkahole theme flip.

Mirrors the date logic in polkahole.ca/index.html, works out which theme is
active on each day for the next N days, and schedules one post per transition
via the Graph API batch endpoint.

Facebook only accepts scheduled times between 10 minutes and roughly 30 days
out, so this keeps a rolling ~4-week window and must re-run weekly:

    0 9 * * 1  cd /path && set -a && . ./.env && set +a && /usr/bin/python3 polkahole_fb_queue.py >> ~/polka_fb.log 2>&1

Already-queued posts are skipped by comparing against what's already scheduled,
so re-running is safe and won't double-post.

Posts to one or more Pages, each with its own voice. A target is skipped
unless BOTH its id and token are set, so you can switch pages on one at a
time. Page tokens are per-page — the Hopes and Dreams token will NOT work
for Polkahole. Get each page's own token from /me/accounts using a
long-lived USER token (derive page tokens from a long-lived user token and
they never expire).

Env:
    POLKAHOLE_PAGE_ID / POLKAHOLE_PAGE_TOKEN   full theme announcements
    DSDA_PAGE_ID      / DSDA_PAGE_TOKEN        builder-angle copy, holidays only
    FB_GRAPH_VERSION  optional, defaults below — check Meta's current version
    DRY_RUN=1         print what would be queued, send nothing
    POST_SEASONS=0    (legacy) see per-target "post_seasons" in TARGETS

Hopes and Dreams is deliberately not a target — that audience follows
biohacking, not polka. Add it to TARGETS if you change your mind.
"""

import os
import sys
import json
import time
import datetime as dt
import urllib.request
import urllib.parse

GRAPH_VERSION = os.environ.get("FB_GRAPH_VERSION", "v21.0")
DRY_RUN = os.environ.get("DRY_RUN") == "1"

SITE = "https://polkahole.ca/"
SINGLE = "https://polkahole.ca/no-noodle-required.html"

# Facebook rejects scheduled_publish_time beyond ~30 days with
# "(#100) The specified scheduled publish time is invalid." Verified the hard
# way: 18 days out accepted, 44 days out refused. Stay comfortably under it and
# re-run weekly — the dedupe below makes repeat runs free.
HORIZON_DAYS = 27
POST_HOUR = 9               # local hour to post on the day the theme flips
BATCH_LIMIT = 50

# Don't announce a skin that's only up for a couple of days (e.g. the two-day
# winter gap between St Patrick's and the equinox) — it reads as noise.
MIN_RUN_DAYS = 5
# Seasons change 4x a year and are far less interesting than the holidays.
# POST_SEASONS=0 queues holidays only.
SEASONS = {"spring", "summer", "autumn", "winter"}
POST_SEASONS = os.environ.get("POST_SEASONS", "1") != "0"


# ---------------------------------------------------------------- date logic
# (keep in step with resolveTheme() in index.html)

def nth_weekday(year, month, weekday, n):
    """weekday: Mon=0 .. Sun=6 (python). n is 1-based."""
    first = dt.date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + dt.timedelta(days=offset + (n - 1) * 7)


def easter_sunday(year):
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return dt.date(year, month, day)


def resolve_theme(day):
    md = day.month * 100 + day.day

    # the day itself wins over every season and holiday
    if day.day == 13 and day.weekday() == 4:        # Friday
        return "fridaythe13th"

    if 1201 <= md <= 1226:
        return "christmas"
    if md >= 1227 or md <= 105:
        return "newyear"
    if 207 <= md <= 214:
        return "valentines"
    if 310 <= md <= 317:
        return "stpatricks"

    diff = (day - easter_sunday(day.year)).days
    if -6 <= diff <= 1:
        return "easter"

    if 625 <= md <= 701:
        return "canadaday"
    if 702 <= md <= 705:
        return "july4"

    for tg in (nth_weekday(day.year, 10, 0, 2),    # Canadian: 2nd Monday Oct
               nth_weekday(day.year, 11, 3, 4)):   # American: 4th Thursday Nov
        if -3 <= (day - tg).days <= 1:
            return "thanksgiving"

    if 915 <= md <= 1005:
        return "oktoberfest"
    if 1015 <= md <= 1031:
        return "halloween"
    if 320 <= md <= 620:
        return "spring"
    if 621 <= md <= 921:
        return "summer"
    if 922 <= md <= 1220:
        return "autumn"
    return "winter"


# ---------------------------------------------------------------- post copy

COPY = {
    "fridaythe13th": (
        "\U0001f319 It's Friday the 13th, so the site just turned the lights out.\n\n"
        "Midnight skin, moons falling down the page, and No Noodle Required front and centre "
        "— a cheerful oompah singalong about a young man who does not require a flotation device.\n\n"
        "Back to the house lights tomorrow.", SINGLE),
    "christmas": (
        "\U0001f384 Polkahole has gone full Christmas. Deep green, blood red, snow coming down over the tuba.\n\n"
        "Jingle all the polka.", SITE),
    "newyear": (
        "✨ New year, same polka.\n\n"
        "The site's in midnight and gold until the 5th. Three albums and thirty-seven tracks waiting for you.", SITE),
    "valentines": (
        "♥ 100% pure polka love.\n\n"
        "The site's gone rose for Valentine's. Dieter insists this was his idea.", SITE),
    "stpatricks": (
        "☘ Shamrockin' polka power.\n\n"
        "Emerald everything through the 17th.", SITE),
    "easter": (
        "✿ Hoppy polka power — the site's gone pastel for Easter week.", SITE),
    "canadaday": (
        "\U0001f341 True north polka power. Red and white until the 1st.\n\n"
        "Built in rural New Brunswick, which explains a lot.", SITE),
    "july4": (
        "★ Star-spangled polka. The site's in red, white and blue for the 4th.", SITE),
    "thanksgiving": (
        "\U0001f33e Give thanks, give polka. Harvest colours on the site this week.\n\n"
        "Grateful for: three albums, thirty-seven tracks, and exactly one human.", SITE),
    "oktoberfest": (
        "\U0001f968 ES IST OKTOBERFEST, BABY.\n\n"
        "Bavarian blue on the site until October 5th. This is the band's natural habitat.", SITE),
    "halloween": (
        "\U0001f383 Spooky polka power.\n\n"
        "Pumpkin orange on near-black purple, bats drifting down the page. Horst finds this all very dramatic.", SITE),
    "spring": (
        "❀ Spring-loaded polka power. The site's gone green and growing.", SITE),
    "summer": (
        "☀ Sun's out, tubas out. Summer colours on the site.", SITE),
    "autumn": (
        "\U0001f342 Harvest-grade polka power. Leaves falling down the page.", SITE),
    "winter": (
        "❄ Cold hands, hot brass. The site's gone iced over for winter.", SITE),
}


# A different voice for the DSDA page: that audience follows the building,
# not the band. Only the themes with something to say about the craft.
DSDA_COPY = {
    "fridaythe13th": (
        "\U0001f319 polkahole.ca detects Friday the 13th and redecorates itself \u2014 midnight palette, "
        "moons falling down the page, the single pushed to the top.\n\n"
        "No cron, no scheduled job. The date check runs client-side on load, so it fires "
        "every Friday the 13th from here on with nothing to maintain.", SINGLE),
    "christmas": (
        "\U0001f384 The seasonal theming on polkahole.ca just rolled over to Christmas on its own.\n\n"
        "Fifteen skins, holidays computed rather than hardcoded \u2014 Easter and both Thanksgivings "
        "track the calendar instead of needing a yearly edit.", SITE),
    "halloween": (
        "\U0001f383 polkahole.ca went pumpkin-on-purple by itself this morning.\n\n"
        "One of fifteen skins that swap automatically by date.", SITE),
    "newyear": (
        "\u2728 New year, same polka. polkahole.ca rolled itself over to midnight and gold.", SITE),
    "thanksgiving": (
        "\U0001f33e polkahole.ca found Thanksgiving on its own \u2014 and it knows the Canadian one "
        "is the second Monday of October while the American one is the fourth Thursday of November.\n\n"
        "Computed, not hardcoded.", SITE),
}

# Each target is skipped unless BOTH its id and token are set, so you can
# switch pages on one at a time.
TARGETS = [
    {
        "name": "polkahole",
        "page_id": os.environ.get("POLKAHOLE_PAGE_ID", ""),
        "token": os.environ.get("POLKAHOLE_PAGE_TOKEN", ""),
        "copy": COPY,
        "post_seasons": True,
    },
    {
        "name": "dsda",
        "page_id": os.environ.get("DSDA_PAGE_ID", ""),
        "token": os.environ.get("DSDA_PAGE_TOKEN", ""),
        "copy": DSDA_COPY,          # only the themes present here get posted
        "post_seasons": False,
    },
]


# ---------------------------------------------------------------- scheduling

def transitions(start, days, post_seasons=True):
    """Yield (date, theme) for each theme change worth announcing.

    Skips runs shorter than MIN_RUN_DAYS, and optionally skips the four
    seasons, so the queue is holidays rather than a changelog.
    """
    # +40 days of lookahead so the final run's true length is known
    series = [(start + dt.timedelta(days=i), resolve_theme(start + dt.timedelta(days=i)))
              for i in range(days + 40)]

    prev = resolve_theme(start - dt.timedelta(days=1))
    i = 0
    while i < len(series):
        day, theme = series[i]
        if theme == prev:
            i += 1
            continue
        run = 1
        while i + run < len(series) and series[i + run][1] == theme:
            run += 1
        prev = theme
        i += run
        if day >= start + dt.timedelta(days=days):
            break
        if run < MIN_RUN_DAYS:
            continue
        if theme in SEASONS and not post_seasons:
            continue
        yield day, theme


def graph(path, params, method="GET"):
    url = f"https://graph.facebook.com/{GRAPH_VERSION}/{path}"
    data = urllib.parse.urlencode(params).encode()
    if method == "GET":
        req = urllib.request.Request(f"{url}?{data.decode()}")
    else:
        req = urllib.request.Request(url, data=data, method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def already_queued(page_id, token):
    """Unix times already scheduled on this page, so re-runs don't double up."""
    try:
        res = graph(f"{page_id}/scheduled_posts",
                    {"access_token": token,
                     "fields": "scheduled_publish_time", "limit": "100"})
        return {p.get("scheduled_publish_time") for p in res.get("data", [])}
    except Exception as e:
        print(f"    ! couldn't read existing scheduled posts ({e}); continuing without dedupe")
        return set()


def queue_for(target, today):
    name = target["name"]
    page_id, token = target["page_id"], target["token"]
    copy = target["copy"]

    if not page_id or not token:
        print(f"[{name}] no page id/token set \u2014 skipping")
        return
    print(f"[{name}] page {page_id}")

    existing = set() if DRY_RUN else already_queued(page_id, token)
    planned = []

    for day, theme in transitions(today, HORIZON_DAYS, target["post_seasons"]):
        if theme not in copy:            # this page doesn't care about this one
            continue
        when = dt.datetime.combine(day, dt.time(POST_HOUR, 0))
        ts = int(when.timestamp())
        if ts < time.time() + 900:          # must be >10 min out
            continue
        if ts > time.time() + 29 * 86400:   # and inside Facebook's ~30-day ceiling
            continue
        if ts in existing:
            print(f"    = {day} {theme:<14} already queued")
            continue
        message, link = copy[theme]
        planned.append({
            "method": "POST",
            "relative_url": f"{page_id}/feed",
            "body": urllib.parse.urlencode({
                "message": message,
                "link": link,
                "published": "false",
                "scheduled_publish_time": ts,
            }),
        })
        print(f"    + {day} {when.strftime('%H:%M')}  {theme}")

    if not planned:
        print(f"    nothing new for {name}")
        return
    print(f"    {len(planned)} post(s) to schedule")
    if DRY_RUN:
        return

    for i in range(0, len(planned), BATCH_LIMIT):
        chunk = planned[i:i + BATCH_LIMIT]
        res = graph("", {"access_token": token, "batch": json.dumps(chunk)}, method="POST")
        for item in res:
            if item.get("code") == 200:
                print(f"    ok  {json.loads(item['body']).get('id')}")
            else:
                print(f"    ERR {item.get('code')}: {item.get('body')}")


def main():
    today = dt.date.today()
    if DRY_RUN:
        print("DRY_RUN=1 \u2014 nothing will be sent.\n")
    for target in TARGETS:
        queue_for(target, today)
        print()


if __name__ == "__main__":
    main()
