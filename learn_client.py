"""
learn_client.py — /learn command core logic (shared module).

Researches a topic via PubMed/NCBI, feeds the FULL text into the shared KB
(incremental index — fast, no full rebuild), and records the topic in
learned_topics.json so the publisher's mining engine can pick it up (and the
related subjects it mines from the freshly-fed KB) for future posts.

Shared by:
  - hopes_api.py  (APK, primary)   — /learn command  (separate process -> caller restarts publisher)
  - bot.py        (publisher, secondary) — /learn command + mining integration

The KB dir is the main site's knowledge_base (the APK's is a symlink to it),
so both processes operate on the same corpus.
"""
import os
import sys
import json
import re
from datetime import datetime

SITE = os.path.dirname(os.path.abspath(__file__))
if SITE not in sys.path:
    sys.path.insert(0, SITE)
os.chdir(SITE)

LEARNED_TOPICS_FILE = os.path.join(SITE, "learned_topics.json")


def _norm(t):
    return re.sub(r'[^a-z0-9]+', ' ', (t or '').lower()).strip()


def _load_learned():
    if os.path.exists(LEARNED_TOPICS_FILE):
        try:
            with open(LEARNED_TOPICS_FILE) as f:
                data = json.load(f)
                if isinstance(data, list):
                    return data
        except Exception as e:
            print(f"[LEARN] failed to read learned_topics.json: {e}")
    return []


def _save_learned(topics):
    with open(LEARNED_TOPICS_FILE, "w") as f:
        json.dump(topics, f, indent=2)


def get_learned_topics():
    """Return the list of learned topic dicts (newest first)."""
    return _load_learned()


def add_learned_topic(topic, studies=0, full_text=0, chunks=0):
    """Record a topic in learned_topics.json (dedup by normalized name)."""
    learned = _load_learned()
    norm_new = _norm(topic)
    learned = [t for t in learned if _norm(t.get("topic")) != norm_new]
    learned.insert(0, {
        "topic": topic,
        "learned_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "studies": studies,
        "full_text": full_text,
        "chunks": chunks,
    })
    _save_learned(learned)
    return learned


def learn_topic(topic, limit=4, knowledge=None):
    """Research `topic` via PubMed/NCBI, feed FULL text into the KB, and record
    it in learned_topics.json. Returns a summary dict.

    `knowledge` (optional): a KnowledgeClient to use for indexing. If the caller
    (e.g. the APK) passes its own in-memory client, that client's index is updated
    in place (and saved to disk). If None, a fresh client is loaded from disk.

    NOTE: this updates the on-disk FAISS index (and the passed client's in-memory
    copy). If called from a SEPARATE process than the publisher (i.e. the APK),
    the caller must restart the publisher service so its in-memory index picks
    up the new chunks.
    """
    from research_client import ResearchClient
    if knowledge is None:
        from knowledge_client import KnowledgeClient
        knowledge = KnowledgeClient()  # loads existing index (fast)
    research = ResearchClient()

    # --- PubMed research + full text (mirrors bot.feed_kb_from_pubmed) ---
    try:
        studies = research.search_studies(topic, limit=limit)
    except Exception as e:
        return {"ok": False, "error": f"PubMed search failed: {e}"}
    studies = [s for s in (studies or []) if s.get("abstract", "").strip()]

    lines = [
        f"TOPIC: {topic}",
        f"SOURCE: PubMed/PMC full text (ingested {datetime.now().strftime('%Y-%m-%d')} via /learn)",
        "",
    ]
    n_full = 0
    for s in studies:
        lines.append(f"### {s.get('title', '(untitled)')}")
        meta = []
        if s.get("journal"):
            meta.append(str(s["journal"]))
        if s.get("year"):
            meta.append(str(s["year"]))
        if meta:
            lines.append(" | ".join(meta))
        if s.get("doi"):
            lines.append(str(s["doi"]))
        lines.append("")
        body = None
        if s.get("pmid"):
            try:
                import time as _t
                _t.sleep(0.5)  # pace between papers (keyless NCBI 3 req/s)
                body = research.full_text_for_pmid(s["pmid"])
            except Exception as e:
                print(f"[LEARN] full-text attempt failed for {s.get('pmid')}: {e}")
        if body:
            n_full += 1
            lines.append(body.strip())
        else:
            lines.append(s["abstract"].strip())
        lines.append("")

    n_chunks = 0
    if studies:
        text = "\n".join(lines)
        slug = re.sub(r"[^a-z0-9]+", "_", topic.lower()).strip("_")[:60] or "learned"
        fname = f"{slug}_{datetime.now().strftime('%Y%m%d')}.txt"
        n_chunks = knowledge.add_text_document(text, fname, subfolder="pubmed_feed")

    # --- record in learned_topics.json ---
    add_learned_topic(topic, studies=len(studies), full_text=n_full, chunks=n_chunks)

    return {
        "ok": True,
        "topic": topic,
        "studies": len(studies),
        "full_text": n_full,
        "chunks": n_chunks,
    }
