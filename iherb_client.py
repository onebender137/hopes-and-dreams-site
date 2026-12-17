"""iHerb affiliate client -- primary CTA for the Hopes & Dreams supplement lane.

Why this exists
---------------
Amazon.ca links don't convert our world traffic (US/Ireland/Singapore). iHerb
ships to 180+ countries and pays 5% (10% intro for the first 3 months), so it
is the PRIMARY affiliate CTA. Amazon stays as the fallback.

Design / deploy-safety
----------------------
- IHERB_AFF_ID is the affiliate tracking id (read from Config.IHERB_AFF_ID,
  falling back to the IHERB_AFF_ID env var).
- When IHERB_AFF_ID is SET: links get ?aff=<id> appended and iHerb is primary.
- When IHERB_AFF_ID is UNSET: the client is disabled and callers fall back to
  Amazon (existing behavior). So this file is safe to deploy BEFORE the
  affiliate id lands -- nothing changes until the id is set + the service restarts.

- The product map (iherb_products.json) links each recurring supplement name to
  a specific iHerb product URL (no aff param baked in). Unmapped supplements
  fall back to an iHerb search URL (?q=<kw>&aff=<id>).
"""
import json
import os
import re
import urllib.parse
from pathlib import Path

BASE = "https://www.iherb.com"
_MAP_FILE = Path(__file__).parent / "iherb_products.json"


def _norm(s):
    """Normalize a supplement name for map lookup (lowercase, alnum, single spaces)."""
    s = (s or "").lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


class IHerbClient:
    def __init__(self, aff_id=None, map_path=None):
        if aff_id is None:
            try:
                from config import Config
                aff_id = getattr(Config, "IHERB_AFF_ID", "")
            except Exception:
                aff_id = ""
        if not aff_id:
            aff_id = os.getenv("IHERB_AFF_ID", "")
        self.aff_id = (aff_id or "").strip()
        self._map = self._load(map_path or _MAP_FILE)

    @property
    def enabled(self):
        return bool(self.aff_id)

    def _load(self, path):
        try:
            with open(path) as f:
                data = json.load(f)
            return {_norm(k): v for k, v in data.items() if v}
        except Exception as e:
            print(f"[iHerb] product map not loaded ({path}): {e}")
            return {}

    def _with_aff(self, url):
        sep = "&" if "?" in url else "?"
        return f"{url}{sep}aff={self.aff_id}"

    def _match(self, keyword):
        """Return a mapped iHerb URL for keyword (exact, then longest containment)."""
        key = _norm(keyword)
        if key in self._map:
            return self._map[key]
        best = None
        for k, v in self._map.items():
            if not k:
                continue
            if k in key or key in k:
                if best is None or len(k) > len(best[0]):
                    best = (k, v)
        return best[1] if best else None

    def product_link(self, keyword):
        """Direct iHerb product link from the map, or None if unmapped/disabled."""
        if not self.enabled:
            return None
        url = self._match(keyword)
        return self._with_aff(url) if url else None

    def search_link(self, keyword):
        """iHerb search URL for any keyword (the universal fallback)."""
        if not self.enabled:
            return None
        q = urllib.parse.quote_plus((keyword or "").strip())
        return f"{BASE}/search?q={q}&aff={self.aff_id}"

    def primary_link(self, keyword):
        """iHerb product link, else iHerb search link, else None (-> caller uses Amazon)."""
        return self.product_link(keyword) or self.search_link(keyword)

    def disclaimer(self):
        return "As an iHerb affiliate, I may earn a commission from qualifying purchases."


_CLIENT = None


def get_client():
    """Module-level singleton (aff_id is read at construction; restart picks up changes)."""
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = IHerbClient()
    return _CLIENT
