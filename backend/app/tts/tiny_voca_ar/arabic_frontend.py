"""MSA front end: undiacritized text -> phonemes + stress, for an Arabic tiny-voca.

text --(split at punctuation)--> phrases --CATT diacritizer--> fully vowelled phrases --rules--> phonemes

Rules (MSA, connected speech):
  * definite article: sun letters assimilate the l (al+shams -> aʃʃams), moon letters keep it
  * hamzat al-wasl: pronounced (ʔa / ʔi) only at the start of a phrase, elided inside it; a preceding
    long vowel is shortened (fiː + l -> fil), a preceding sukun gets a helping vowel (min + al -> mina l)
  * shadda -> doubled consonant; tanween -> vowel + n; long vowels from ا و ي ى and dagger alif
  * ta marbuta: t + case vowel inside a phrase, dropped at a pause (pausal -a)
  * pausal forms (before punctuation / at the end): final short vowel and -un/-in dropped, -an -> aː
  * emphasis: a / aː next to an emphatic (sˤ dˤ tˤ ðˤ), q, or after x ɣ r -> back ɑ / ɑː; dark l in الله
  * word stress by syllable weight: superheavy final > heavy penult > antepenult
Inside a phrase the case ending is marked optional (Phone.optional): the voice sometimes drops it, and
the aligner keeps it only when the audio has it.
"""
from dataclasses import dataclass, field
import re
import unicodedata

FATHA, DAMMA, KASRA, SUKUN, SHADDA = "َ", "ُ", "ِ", "ْ", "ّ"
FATHATAN, DAMMATAN, KASRATAN, DAGGER = "ً", "ٌ", "ٍ", "ٰ"
MARKS = {FATHA, DAMMA, KASRA, SUKUN, SHADDA, FATHATAN, DAMMATAN, KASRATAN, DAGGER}
SHORT = {FATHA: "a", DAMMA: "u", KASRA: "i"}
TANWEEN = {FATHATAN: "a", DAMMATAN: "u", KASRATAN: "i"}

CONS = {"ء": "ʔ", "أ": "ʔ", "إ": "ʔ", "ؤ": "ʔ", "ئ": "ʔ", "ب": "b", "ت": "t", "ث": "θ", "ج": "dʒ", "ح": "ħ",
        "خ": "x", "د": "d", "ذ": "ð", "ر": "r", "ز": "z", "س": "s", "ش": "ʃ", "ص": "sˤ", "ض": "dˤ", "ط": "tˤ",
        "ظ": "ðˤ", "ع": "ʕ", "غ": "ɣ", "ف": "f", "ق": "q", "ك": "k", "ل": "l", "م": "m", "ن": "n", "ه": "h",
        "و": "w", "ي": "j", "ة": "t"}
SUN = set("تثدذرزسشصضطظلن")
EMPHATIC = {"sˤ", "dˤ", "tˤ", "ðˤ", "q", "lˤ"}
BACKING_BEFORE = {"x", "ɣ", "r"}            # back a/aː when they precede the vowel
CONSONANTS = sorted(set(CONS.values()) | {"lˤ"})
VOWELS = ["a", "i", "u", "aː", "iː", "uː", "ɑ", "ɑː"]
LONG = {"aː", "iː", "uː", "ɑː"}
VOICELESS = {"ʔ", "t", "θ", "ħ", "x", "s", "ʃ", "sˤ", "tˤ", "f", "q", "k", "h"}
PAUSE_PUNCT = "،,.؟?!:;؛…"

# Words whose spelling cannot be read letter by letter; a case vowel written on the last letter is added.
LEXICON = {"أولئك": "ʔulaːʔika", "طه": "tˤaːhaː", "داود": "daːwuːd", "داوود": "daːwuːd"}
# Words that hide a long aː (written without the dagger alif): it follows the letter in the group.
HIDDEN_ALIF = re.compile(
    r"[وفأ]?[بكل]?(ه)(?:ذ[اهي]|ذان|ذين|ؤلاء|كذا|هنا)|[وفأ]?[بكل]?(ذ)لك(?:م|ما|ن)?"
    r"|[وف]?(ل)كن(?:ي|ني|نا|ا|ك|كم|ه|ها|هم|هما|ما)?|[وف]?(?:[بك]?ال|[بكل])?إ(ل)ه(?:ي|نا|ك|كم|ه|ها|هم|ين)?"
    r"|[وف]?(?:[بك]?ا|ل)لرح(م)ن|[وفأ]?[بكت]?ال(ل)هم?|[وف]?ل(ل)ه")
ALLAH = re.compile(r"[وفأ]?[بكت]?اللهم?|[وف]?لله")
RELATIVE = re.compile(r"[وف]?[بك]?ا(ل)(?:ذي|تي|ذين)|[وف]?ل(ل)(?:ذي|تي|ذين)")   # الَّذي: one l written, two said


@dataclass
class Phone:
    p: str
    word: int                 # word index in the utterance (-1 = boundary/punctuation token)
    stress: int = 0
    optional: bool = False    # case ending inside a phrase: the aligner may drop it


@dataclass
class Result:
    phrases: list             # diacritized phrases
    phones: list = field(default_factory=list)

    def symbols(self):
        return [x.p for x in self.phones]


_diacritizer = None


def diacritize(phrases, batch_size=32):               # needs catt-tashkeel; the site uses ../tashkeel.py
    global _diacritizer
    if _diacritizer is None:
        from catt_tashkeel import CATTEncoderDecoder
        _diacritizer = CATTEncoderDecoder()
    todo = [p for p in phrases if p.strip()]
    out = iter(_diacritizer.do_tashkeel_batch(todo, batch_size=batch_size, verbose=False)) if todo else iter([])
    return [next(out) if p.strip() else "" for p in phrases]


def normalize(text):
    text = unicodedata.normalize("NFC", text).replace("ـ", "")          # tatweel
    text = re.sub(r"[\"'«»“”()\[\]{}<>*_~`]", " ", text)
    text = re.sub(r"\s*-\s*", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def split_phrases(text):
    """[(phrase, punct)] split at pause punctuation; punct is the closing mark or '' at the end."""
    parts = re.split(f"([{re.escape(PAUSE_PUNCT)}]+)", normalize(text))
    out = []
    for i in range(0, len(parts), 2):
        ph = parts[i].strip(); pu = parts[i + 1][0] if i + 1 < len(parts) else ""
        if ph:
            out.append((ph, pu))
        elif pu and out:
            out[-1] = (out[-1][0], out[-1][1] or pu)
    return out


def letters(word):
    """[(letter, set_of_marks)] with marks attached to the preceding letter."""
    out = []
    for ch in word:
        if ch in MARKS and out:
            out[-1][1].add(ch)
        elif "ء" <= ch <= "ي" or ch == "ٱ":
            out.append([ch, set()])
    return out


def strip_marks(s):
    return "".join(c for c in s if c not in MARKS)


def _bare(L):
    return "".join(c for c, _ in L).replace("ٱ", "ا")


def article(L):
    """Index of the l of a definite article (ال after optional proclitics, or لل), else None. The letters alone
    cannot tell والِد, بالي, اِلتَقى or لَلَيلى from an article, so the marks decide."""
    bare = _bare(L)
    m = re.match(r"[وف]?(?:[بك]|ت(?=الله))?ال(?=..)|[وف]?لل(?=..)", bare)
    if not m:
        return None
    i = m.end() - 1
    marks, (after, after_marks) = L[i][1], L[i + 1]
    if SHADDA in marks and after in SUN - {"ل"} and not RELATIVE.fullmatch(bare):
        return i                                        # الّشمس, the shadda typed one letter early
    if SHADDA in marks or (marks & set(SHORT) and after != "ا"):
        return None
    if bare[i - 1] == "ا" and (L[i - 1][1] & {KASRA, DAMMA} or (                    # اِلتَقى, الْتَقَتْ
            SUKUN in marks and after in SUN - {"ل"} and after_marks and SHADDA not in after_marks)):
        return None
    return i


def lengthens(L, i):
    """L[i] is a و/ي with no mark of its own that only lengthens the vowel before it."""
    if i == 0 or L[i][0] not in "وي" or L[i][1] or L[i - 1][0] in "اىآ":
        return False
    if i + 1 < len(L) and L[i + 1][0] in "اى" and not (L[i][0] == "و" and L[i + 1][0] == "ا" and i + 2 == len(L)):
        return False                                    # أنواع: a consonant; كتبوا: long, with a silent alif
    before = L[i - 1][1] - {SHADDA}
    return before == {DAMMA if L[i][0] == "و" else KASRA} or (not before and i - 1 != article(L))


def complete(L):
    """Write out the marks that careful spelling leaves to the reader, in place: the vowel a long letter implies,
    the shadda of a sun letter, the doubled l of الَّذي, hidden long vowels. A mark that is written stays, and a
    consonant that is still bare afterwards has no vowel."""
    bare, n = _bare(L), len(L)
    for i in range(1, n):
        c, m = L[i]
        if c in "اى":
            if FATHATAN in m:                           # عِلماً and عِلمًا are one spelling
                L[i - 1][1].discard(FATHA); L[i - 1][1].add(FATHATAN)
            m &= {KASRA, DAMMA}                         # these mark a hamzat al-wasl: وَاِرحَل
        elif m == {SUKUN} and (c, L[i - 1][1] - {SHADDA}) in (("و", {DAMMA}), ("ي", {KASRA})):
            m.clear()                                   # some editions write the long vowels of نُوْر and فِيْ so
    if (r := RELATIVE.fullmatch(bare)):
        L[r.end(r.lastindex) - 1][1].update({SHADDA, FATHA})
    if (r := re.fullmatch(r"[وف]?ل(ل)(?:يل|يالي|هو)", bare)) and FATHA in L[r.start(1)][1] and not L[-1][1] & set(TANWEEN):
        L[r.start(1)][1].add(SHADDA)                    # لِلَيلِ, "for the night"
    h = HIDDEN_ALIF.fullmatch(bare)
    if h:
        i = h.start(h.lastindex)
        if L[i][0] != "ل" or bare[i + 1] != "ك" or not L[i + 1][1] & {DAMMA, FATHA}:      # not لَكُنّا
            L[i][1].difference_update(set(SHORT) | {SUKUN}); L[i][1].add(DAGGER)
            if ALLAH.fullmatch(bare):
                L[i][1].add(SHADDA)
    a = article(L)
    if a is not None and L[a + 1][0] in SUN:
        L[a + 1][1].discard(SUKUN); L[a + 1][1].add(SHADDA)
    for c, m in L[:a or 0]:                             # what stands before an article has one vowel only
        if c == "ب":
            m.discard(FATHA)
        if c in "وفبكل" and not m:
            m.add(KASRA if c in "بل" else FATHA)
    long = [lengthens(L, i) for i in range(n)]
    for i, (c, m) in enumerate(L):
        if i == a or c in "اٱىآ" or long[i] or m - {SHADDA}:
            continue
        nxt = L[i + 1][0] if i + 1 < n else ""
        if nxt and nxt in "اى" and not L[i + 1][1] and not (c == "و" and nxt == "ا" and i + 2 == n):
            m.add(FATHA)
        elif nxt and long[i + 1]:
            m.add(DAMMA if nxt == "و" else KASRA)
        elif c == "إ" or (c == "أ" and i == 0):
            m.add(KASRA if c == "إ" else FATHA)
    return L


def _join_prefix(L, first_in_phrase):
    """Say what the spelling of a word's opening hides: the article and any hamzat al-wasl.
    -> (opening phones, letters left to read, starts_with_wasl)"""
    a = article(L)
    bare = _bare(L)
    if a is not None:
        alif = L[a - 1][0] in "اٱ"
        prefix, rest = L[:a - 1] if alif else L[:a], L[a:]
        if rest[1][0] == "ا":                           # الاِسم: the l takes the helping vowel, the alif is silent
            rest = [["ل", (rest[0][1] & set(SHORT)) or {KASRA}]] + rest[2:]
        elif rest[1][0] in SUN:
            rest = rest[1:]                             # silent l; the sun letter carries its shadda
        else:
            rest = [["ل", {SUKUN}]] + rest[1:]
        opening = [("ʔ", False), ("a", False)] if not prefix and first_in_phrase else []
        return opening, prefix + rest, not prefix
    if bare[0] == "ا":
        v = SHORT.get(min(L[0][1] & set(SHORT), default=None))
        if v is None:                                   # الَّذي opens with a, other words with i
            v = "a" if RELATIVE.fullmatch(bare) else "i"
        return [("ʔ", False), (v, False)] if first_in_phrase else [], L[1:], True
    k = re.match(r"[وف]?[بكل]?", bare).end()
    if k and k + 2 < len(L) and L[k][0] in "اٱ":        # وَاِرحَل, فَاستَمَعَ, بِاِسمِ, وَاتَّقى
        after, m = L[k + 1]
        vowelless = after not in "اىآويأإ" and not m - {SUKUN}
        if L[k][1] or vowelless or (after == "ت" and SHADDA in m) or RELATIVE.fullmatch(bare):
            if L[k - 1][0] == "ب":                      # the alif is no sign of a fatha here
                L[k - 1][1].discard(FATHA); L[k - 1][1].add(KASRA)
            return [], L[:k] + L[k + 1:], False
    return [], L, False


def word_phones(word, first_in_phrase, last_in_phrase, verse_end=None):
    """Phones of one diacritized word -> (list of (phone, optional), starts_with_wasl).

    verse_end (poetry): None = prose pausal forms at a phrase end; False = the phrase ends inside a
    verse, so its last vowel is said as written; True = end of a verse, the last vowel is said and
    lengthened (the rhyme's ishbaa)."""
    L = letters(word)
    if not L:
        return [], False
    bare = _bare(L)
    complete(L)
    if bare in LEXICON:
        out, wasl, L = [(s, False) for s in re.findall(r"dʒ|sˤ|dˤ|tˤ|ðˤ|lˤ|[a-zʔʕħθðʃɣχ]ː?", LEXICON[bare])], False, L[-1:]
        if out[-1][0] in VOWELS or not L[0][1] & (set(SHORT) | set(TANWEEN)):
            return out, wasl
        out.pop()                                       # read again below, with its case vowel
    else:
        if bare in ("مائة", "مئة"):
            L[0][1].add(KASRA)
        if bare in ("مائة", "عمرو"):                     # a letter that is written and never said
            silent = L.pop(1 if bare == "مائة" else 3)
            if bare == "عمرو":
                L[-1][1].update(silent[1] - {SUKUN})
        out, L, wasl = _join_prefix(L, first_in_phrase)
    n = len(L)
    for i, (c, m) in enumerate(L):
        last = i == n - 1
        prev_v = out[-1][0] if out else ""
        if c in "اىٱ":
            if prev_v == "a":
                out[-1] = ("aː", False)
            elif i and FATHATAN in L[i - 1][1] or (last and i and L[i - 1][0] == "و"):
                pass                                    # tanween's alif; silent alif after plural waw (كتبوا)
            elif c == "ى" and prev_v == "i":
                out[-1] = ("iː", False)
            elif prev_v != "aː":
                out.append(("aː", False))
            continue
        if c == "آ":
            out += [("ʔ", False), ("aː", False)]; continue
        if c in "وي" and not m and prev_v == ("u" if c == "و" else "i"):
            out[-1] = (prev_v + "ː", False); continue
        vowel = min(m & (set(SHORT) | set(TANWEEN)), default=None)
        if c == "ة" and last_in_phrase and (verse_end is None or not vowel):
            if verse_end is not None:
                out.append(("h", False))                # a verse that pauses on ة says h
            continue
        cons = CONS.get(c)
        if cons is None:
            continue
        out.append((cons, False))
        if SHADDA in m:
            out.append((cons, False))
        if DAGGER in m:
            out.append(("aː", False))
        elif vowel in TANWEEN:
            v = TANWEEN[vowel]
            if last_in_phrase and verse_end:
                out.append((v + "ː", False))
            elif last_in_phrase and verse_end is False:
                out += [(v, False), ("n", False)]
            elif last_in_phrase:
                if v == "a" and c != "ة":
                    out.append(("aː", False))
            else:
                out += [(v, True), ("n", True)]
        elif vowel:
            v = SHORT[vowel]
            if last and last_in_phrase and verse_end:
                out.append((v + "ː", False))            # verse end: the rhyme vowel is said long
            elif last and last_in_phrase and verse_end is False:
                out.append((v, False))                  # inside a verse: said as written
            elif last and last_in_phrase:
                pass                                    # pausal: final short vowel dropped
            else:
                out.append((v, last))
    if ALLAH.fullmatch(bare):                           # the dark l of الله, light after i: بِاللَه
        k = next(k for k, (p, _) in enumerate(out) if p == "aː")
        if k < 3 or out[k - 3][0] != "i":
            out[k - 1] = ("lˤ", False)
    return out, wasl


def emphasis(seq):
    """Back a/aː near emphatics. seq: list of phone strings (one word, or the whole phrase)."""
    out = list(seq)
    for k, p in enumerate(out):
        if p not in ("a", "aː"):
            continue
        prev = out[k - 1] if k else ""; nxt = out[k + 1] if k + 1 < len(out) else ""
        nxt2 = out[k + 2] if k + 2 < len(out) else ""
        if prev in EMPHATIC or prev in BACKING_BEFORE or nxt in EMPHATIC or (nxt not in VOWELS and nxt2 in EMPHATIC and False):
            out[k] = "ɑ" if p == "a" else "ɑː"
    return out


def syllable_stress(phones):
    """Index (into phones) of the stressed vowel of one word, by MSA syllable weight."""
    vidx = [k for k, p in enumerate(phones) if p in VOWELS]
    if not vidx:
        return None
    syl = []                       # (vowel index, weight) weight: 1 light, 2 heavy, 3 superheavy
    for j, k in enumerate(vidx):
        end = vidx[j + 1] - 1 if j + 1 < len(vidx) else len(phones)   # next onset consonant belongs to next syllable
        coda = (vidx[j + 1] - k - 2) if j + 1 < len(vidx) else (len(phones) - k - 1)
        coda = max(coda, 0)
        w = (2 if phones[k] in LONG else 1) + min(coda, 2) - (0 if phones[k] in LONG or coda else 0)
        w = 1 if (phones[k] not in LONG and coda == 0) else (2 if (phones[k] in LONG) + coda == 1 else 3)
        syl.append((k, w))
    if len(syl) == 1:
        return syl[0][0]
    if syl[-1][1] == 3:
        return syl[-1][0]
    if syl[-2][1] >= 2 or len(syl) == 2:
        return syl[-2][0]
    return syl[-3][0]


def phonemize(text, diacritized=None, poetry=False):
    """text -> Result. Tokens: '^' start, '$' end, ' ' word boundary, punctuation marks, phones."""
    parts = split_phrases(text)
    dia = diacritized if diacritized is not None else diacritize([p for p, _ in parts])
    res = Result(phrases=dia)
    res.phones.append(Phone("^", -1))
    wi = 0
    for pi, ((phrase, punct), dphrase) in enumerate(zip(parts, dia)):
        words = dphrase.split()
        pw = []
        for j, w in enumerate(words):
            last_w = j == len(words) - 1
            ve = (pi == len(parts) - 1) if poetry and last_w else None
            seq, wasl = word_phones(w, j == 0, last_w, ve)
            pw.append([seq, wasl])
        # elision across words: wasl after a long vowel shortens it; after a consonant add a helping vowel
        for j in range(1, len(pw)):
            if pw[j][1] and pw[j - 1][0]:
                prev = pw[j - 1][0]
                last = prev[-1][0]
                if last in LONG:
                    prev[-1] = ({"aː": "a", "iː": "i", "uː": "u", "ɑː": "ɑ"}[last], False)
                elif last not in VOWELS:
                    helper = "u" if strip_marks(words[j - 1]) in ("هم", "أنتم", "لكم", "عليهم", "بكم", "منهم") else \
                             ("a" if strip_marks(words[j - 1]) == "من" else "i")
                    prev.append((helper, False))
                elif prev[-1][1]:
                    prev[-1] = (last, False)               # the case vowel carries the liaison: no longer optional
        for j in range(1, len(pw)):
            if strip_marks(words[j]) in ("الله", "اللهم") and pw[j - 1][0] and pw[j - 1][0][-1][0] == "i":
                pw[j][0] = [("l" if p == "lˤ" else p, o) for p, o in pw[j][0]]
        for j, (seq, _) in enumerate(pw):
            if not seq:
                continue
            ps = emphasis([p for p, _ in seq])
            st = syllable_stress(ps)
            if j:
                res.phones.append(Phone(" ", -1))
            for k, (p, (_, opt)) in enumerate(zip(ps, seq)):
                res.phones.append(Phone(p, wi, 1 if k == st else 0, opt))
            wi += 1
        res.phones.append(Phone(punct if punct else " ", -1) if punct else Phone(" ", -1))
    if res.phones[-1].p == " ":
        res.phones.pop()
    res.phones.append(Phone("$", -1))
    return res


def show(res):
    s = []
    for x in res.phones:
        if x.word < 0:
            s.append({"^": "", "$": "", " ": " "}.get(x.p, f" {x.p} "))
        else:
            s.append(("ˈ" if x.stress else "") + x.p + ("?" if x.optional else ""))
    return "".join(s).strip()


if __name__ == "__main__":
    import sys
    for line in sys.argv[1:] or ["نعم، يمكن أن تقدم لهم قطع صغيرة من الحلويات.", "ابدأ بخطوة صغيرة، مثل ترتيب جدولك في الأسبوع القادم."]:
        r = phonemize(line)
        print(line); print("  ", " | ".join(r.phrases)); print("  ", show(r))
