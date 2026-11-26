"""Make Hindi and English names comparable: रामपाल and "Ram Pal Singh" both become "rampal" (+ singh)."""

import re
import unicodedata
from dataclasses import dataclass

from rapidfuzz import fuzz

CONSONANTS = dict(zip(
    "कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसह",
    "k kh g gh n ch chh j jh n t th d dh n t th d dh n p ph b bh m y r l v sh sh s h".split(),
))
NUKTA = {"क": "k", "ख": "kh", "ग": "g", "ज": "z", "फ": "f", "ड": "r", "ढ": "rh"}
VOWELS = dict(zip("अआइईउऊएऐओऔऋ", "a a i i u u e ai o au ri".split()))
SIGNS = dict(zip("ािीुूेैोौृ", "a i i u u e ai o au ri".split()))
TITLES = {"shri", "sri", "shrimati", "smt", "late", "swargiya", "svargiy", "kumari", "km", "mr", "mrs", "dr"}
SURNAMES = {"singh", "kumar", "devi", "yadav", "sharma", "verma", "varma", "prasad", "gupta", "chauhan"}
SAME, ASK = 90, 75


def _devanagari(word: str) -> str:
    """Letters to sounds, dropping the 'a' Hindi doesn't say (राम = ram, कमला = kamla, not rama, kamala)."""
    units: list[list] = []  # [sound, vowel, inherent]
    chars = unicodedata.normalize("NFD", word)
    i = 0
    while i < len(chars):
        c = chars[i]
        nukta = i + 1 < len(chars) and chars[i + 1] == "़"
        if c in CONSONANTS:
            units.append([NUKTA.get(c, CONSONANTS[c]) if nukta else CONSONANTS[c], "a", True])
            i += 2 if nukta else 1
            continue
        if c in VOWELS:
            units.append(["", VOWELS[c], False])
        elif c in SIGNS and units:
            units[-1][1:] = [SIGNS[c], False]
        elif c == "्" and units:  # virama: no vowel
            units[-1][1:] = ["", False]
        elif c in "ंँ" and units:  # nasal
            units[-1][1] += "n"
        i += 1
    if len(units) > 1 and units[-1][2]:
        units[-1][1:] = ["", False]
    for k in reversed(range(1, len(units) - 1)):  # vowel + C(a) + C+vowel: the a goes, right to left
        before, this, after = units[k - 1], units[k], units[k + 1]
        if this[2] and before[1] and after[0] and after[1]:
            this[1:] = ["", False]
    return "".join(s + v for s, v, _ in units)


def _fold(word: str) -> str:
    """Spellings that sound the same: geeta/gita, laxmi/lakshmi, chandar/chandra."""
    word = word.replace("x", "ksh").replace("w", "v").replace("z", "j").replace("q", "k")
    for a, b in (("aa", "a"), ("ee", "i"), ("ii", "i"), ("oo", "u"), ("uu", "u"), ("chh", "ch"), ("sh", "s"), ("ph", "f")):
        word = word.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", word)


@dataclass(frozen=True)
class Name:
    core: str
    surnames: frozenset[str]


def normalise(name: str) -> Name:
    words = re.findall(r"[ऀ-ॿ]+|[a-zA-Z]+", name)
    latin = [_devanagari(w) if re.match(r"[ऀ-ॿ]", w) else w.lower() for w in words]
    latin = [w for w in latin if w and w not in TITLES]
    core = [_fold(w) for w in latin if w not in SURNAMES]
    return Name("".join(core), frozenset(_fold(w) for w in latin if w in SURNAMES))


@dataclass(frozen=True)
class Verdict:
    kind: str  # same | surname | ask | different
    score: int


def compare(a: str, b: str, separate_people: bool = False) -> Verdict:
    """separate_people: two names listed as two people (e.g. brothers) can never be called one person."""
    x, y = normalise(a), normalise(b)
    score = round(fuzz.ratio(x.core, y.core)) if x.core and y.core else 0
    if separate_people or score < ASK:
        return Verdict("different", score)
    if score < SAME:
        return Verdict("ask", score)
    return Verdict("same" if x.surnames == y.surnames else "surname", score)
