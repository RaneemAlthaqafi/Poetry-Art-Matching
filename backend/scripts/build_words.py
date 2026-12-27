"""Count the words of the library, away from the edges of the half-verses, into app/tts/words.db:
what app/tts/joining.py needs to tell a word cut between two halves from two words.
    python scripts/build_words.py
"""
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.poetry.library import get_library, unpack  # noqa: E402
from app.tts.joining import WORDS, bare  # noqa: E402

LEAST = 5
seen: Counter = Counter()
for (verses,) in get_library().db.execute("SELECT verses FROM poems"):
    for v in unpack(verses):
        if len(v) == 2 and v[0] and v[1]:
            for w in bare(v[0]).split()[:-1] + bare(v[1]).split()[1:]:
                if re.fullmatch("[\u0621-\u064a]+", w):
                    seen[w] += 1
WORDS.unlink(missing_ok=True)
con = sqlite3.connect(WORDS)
con.execute("CREATE TABLE words(w TEXT PRIMARY KEY, n INTEGER NOT NULL) WITHOUT ROWID")
con.execute("INSERT INTO words VALUES('', ?)", (sum(seen.values()),))      # the size of the whole count
con.executemany("INSERT INTO words VALUES(?, ?)", sorted((w, n) for w, n in seen.items() if n >= LEAST))
con.commit()
con.execute("VACUUM")
con.close()
print(WORDS, WORDS.stat().st_size // 1024, "KB")
