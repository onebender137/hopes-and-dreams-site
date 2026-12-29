"""What a published article owes its reader: the studies the writer was given, and a caution when
it mentions medications or habit-forming substances. No LLM here, so nothing can be made up."""
import glob
import html
import os
import re

MAX_STUDIES = 5
_BOX = ('margin:24px 0;padding:16px 20px;border:1px solid {c};border-left-width:4px;border-radius:8px;'
        'background:var(--card-bg);color:var(--text-main);font-size:0.95rem;line-height:1.55;text-align:left;')

# Words that say nothing about the subject, so they cannot make a study "relevant".
_GENERIC = set("""about across after against analysis approach approaches axis based beyond biohacking biological
biology chronic clinical cognitive daily deep dose dosing driven during dynamics effect effects enhance enhanced
enhancement enhancing from function health high human impact into leverage leveraging levels low maximizing
mechanism mechanisms mediated modulate modulating modulation natural neural neuro neurobiology optimal
optimization optimize optimized optimizing pathway pathways performance pharmacology protocol protocols receptor
receptors regulation response role science signaling stack stacking strategic strategies strategy supplement
supplementation support supporting synergistic synergy synthesis system systems targeted their through timing
using versus with within""".split())

_MEDS = {
    "methylphenidate": r"methylphenidate|ritalin|concerta",
    "amphetamines": r"amphetamines?|adderall|vyvanse|lisdexamfetamine",
    "modafinil": r"(?:ar)?modafinil",
    "antidepressants": r"antidepressants?|ssris?|snris?|sertraline|fluoxetine|escitalopram|venlafaxine|bupropion",
    "MAO inhibitors": r"maois?|mao inhibitors?|monoamine oxidase inhibitors?|selegiline|phenelzine",
    "levodopa": r"levodopa|sinemet",
    "blood thinners": r"blood thinners?|anticoagulants?|warfarin|apixaban",
    "lithium": r"lithium",
    "benzodiazepines": r"benzodiazepines?|diazepam|alprazolam|clonazepam",
    "opioids": r"opioid (?:medications?|painkillers?|drugs?)|oxycodone|morphine|fentanyl|methadone|buprenorphine",
    "metformin": r"metformin",
    "statins": r"statins?",
    "thyroid medication": r"levothyroxine|thyroid medications?",
    "galantamine": r"galantamine",
}
_HABIT = {
    "kratom": r"kratom|mitragyn\w*|7-hydroxymitragynine|7-oh",
    "nicotine": r"nicotine",
    "phenibut": r"phenibut",
    "tianeptine": r"tianeptine",
}


def _words(text):
    # First five letters: "nicotinic" and "nicotine" are the same subject.
    return {w[:5] for w in re.findall(r"[a-z0-9]{4,}", (text or "").lower()) if w not in _GENERIC}


def is_relevant(topic, study):
    """Shares at least two subject words with the topic (one, when the topic only has one)."""
    want = _words(topic)
    have = _words(f"{study.get('title') or ''} {study.get('abstract') or ''}")
    return bool(want) and len(want & have) >= min(2, len(want))


def study_url(study):
    doi = str(study.get("doi") or "").strip()
    if re.fullmatch(r"https://doi\.org/10\.\d{4,9}/\S+", doi):
        return doi
    pmid = str(study.get("pmid") or "").strip()
    return f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid.isdigit() else None


def studies_in_context(local_context, kb_dir="knowledge_base"):
    """The papers behind the knowledge-base passages the writer was given. Fed PubMed files hold
    several papers each ("### title", journal, DOI, text); this finds the one a passage is from."""
    found = []
    for chunk in re.split(r"(?:\A|\n---\n)(?=\[SOURCE: )", local_context or ""):
        m = re.match(r"\[SOURCE: ([^\]\n]+\.txt)\]\n(.+)", chunk, re.DOTALL)
        if not m:
            continue
        passage = m.group(2).strip()
        for path in glob.glob(os.path.join(kb_dir, "**", glob.escape(m.group(1))), recursive=True):
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
            at = text.find(passage[:200])
            start = text.rfind("### ", 0, at + 4) if at >= 0 else -1
            if start < 0:
                continue
            end = text.find("\n### ", start)
            block = text[start + 4:end if end > 0 else None]
            doi = re.search(r"^https://doi\.org/\S+$", "\n".join(block.split("\n")[:4]), re.MULTILINE)
            if doi:
                found.append({"title": block.split("\n", 1)[0].strip(), "doi": doi.group(0), "abstract": passage})
            break
    return found


def pick_studies(topic, local_context, searched, kb_dir="knowledge_base"):
    """Up to MAX_STUDIES on-topic studies the writer actually had, without repeats."""
    out, seen = [], set()
    for s in [*studies_in_context(local_context, kb_dir), *(searched or [])]:
        url = study_url(s)
        if url and s.get("title") and url.lower() not in seen and is_relevant(topic, s):
            seen.add(url.lower())
            out.append(s)
    return out[:MAX_STUDIES]


def _clean(text):
    return html.escape(re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", str(text or "")))).strip())


def studies_html(studies):
    items = []
    for s in studies or []:
        url = study_url(s)
        if url:
            where = ", ".join(_clean(s[k]) for k in ("journal", "year") if s.get(k))
            items.append(f'<li style="margin:8px 0;"><a href="{html.escape(url)}" target="_blank" rel="noopener noreferrer" '
                         f'style="color:var(--neon-blue);">{_clean(s["title"])}</a>{f" ({where})" if where else ""}</li>')
    if not items:
        return ""
    return (f'<div class="study-box" style="{_BOX.format(c="var(--neon-blue)")}"><h4 style="margin:0 0 8px;">Studies pulled for this article</h4>'
            '<p style="margin:0 0 8px;">These were on the table when this was written. They don\'t back every line above, '
            f'so read them and judge for yourself.</p><ul style="margin:0;padding-left:20px;">{"".join(items)}</ul></div>')


def _mentioned(table, text):
    return [name for name, pattern in table.items() if re.search(rf"\b(?:{pattern})\b", text, re.IGNORECASE)]


def _join(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def caution_html(article_html):
    """A caution naming what the article mentions, or "" when it mentions none of it."""
    text = html.unescape(re.sub(r"<[^>]+>", " ", article_html or ""))
    meds, habit = _mentioned(_MEDS, text), _mentioned(_HABIT, text)
    parts = []
    if meds:
        parts.append(f"This article mentions {_join(meds)}. Supplements can change how medications work, sometimes "
                     "dangerously. Don't start, stop or mix anything without asking your doctor or pharmacist.")
    if habit:
        parts.append(f"{_join(habit)[0].upper()}{_join(habit)[1:]} can be habit-forming.")
        if risky := [h for h in habit if h != "nicotine"]:
            parts.append(f"Mixing {_join(risky)} with opioids, alcohol or sedatives can be deadly.")
    if not parts:
        return ""
    return (f'<div class="caution-box" style="{_BOX.format(c="var(--neon-gold)")}"><strong>Before you try this:</strong> '
            f'{" ".join(parts)}</div>')


def abstract_ends(abstract, head=200, tail=400):
    """Start and end of an abstract: the end is where the finding is."""
    a = re.sub(r"\s+", " ", abstract or "").strip()
    return a if len(a) <= head + tail else f"{a[:head]} [...] {a[-tail:]}"


def blurb(text, limit=200):
    """Preview text that stops at a sentence, or a whole word, instead of mid-word."""
    t = re.sub(r"\s+", " ", text or "").strip()
    if len(t) <= limit:
        return t
    cut = t[:limit]
    end = max(cut.rfind(p) for p in (". ", "! ", "? "))
    return cut[:end + 1] if end >= 80 else cut[:limit - 3].rsplit(" ", 1)[0].rstrip(",;:-") + "..."
