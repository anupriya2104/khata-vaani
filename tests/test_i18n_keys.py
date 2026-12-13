"""Screen texts: a key written twice in one language silently hides the first text (the later one wins)."""
import re
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "static" / "i18n.js").read_text(encoding="utf-8")


def test_every_screen_text_key_appears_once_per_language():
    blocks = re.split(r"\n  (?=[a-z]{2}: \{)", SRC)[1:]
    assert len(blocks) >= 5
    dups = []
    for b in blocks:
        seen = set()
        for key in re.findall(r'(?:^|[\s{,])"?([a-z_0-9]+)"?\s*:\s*"', b):
            if key in seen:
                dups.append(f"{b[:2]}:{key}")
            seen.add(key)
    assert not dups, f"duplicate keys: {dups}"
