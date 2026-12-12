"""ste_lint.py: check Markdown text against ASD-STE100 Issue 9 (Simplified Technical English).

Usage:
    python3 ste_lint.py FILE.md [MORE.md ...] [--terms TERMS.tsv] [--glossary GLOSSARY.md] [--json]
    [--glossary-exclude TEXT] [--dictionary PATH] [--brief] [--base OLD.md] [--level strict|standard|lite] [--rule KEY=LEVEL]

--terms TERMS.tsv is your list of technical names, one on each line: term<TAB>category[<TAB>note].
--glossary FILE.md claims each bold term of that file (four words at most) as a technical name.
You can give --terms and --glossary more than one time.
--brief prints only the findings under their line numbers, and the TOTAL line.
--base OLD.md (one FILE only) reports only the errors that FILE adds compared with OLD.md, and how
many errors of OLD.md it keeps. Checks are not compared. The exit code is 1 only if FILE adds an error.
--level sets the severities of the findings (default standard):
    standard  the severities below.
    lite      an error that a word choice causes (a word that is not approved, an -ing form, a form
              that the dictionary does not list, British spelling, a gender word) is a check. The
              errors of structure and grammar stay errors.
    strict    standard, and a word that is not in the dictionary or a probable proper noun is an
              error: each name must be in the term list.
--rule KEY=LEVEL sets the level of each finding whose type is KEY, or whose rule numbers include
KEY (for example --rule contraction=check, --rule 3.4=off). LEVEL is error, check, or off. "off"
removes the finding. A --rule wins over --level; when two --rule apply, the last one wins. You
can give --rule more than one time. The counts, the exit code, and --base use these levels.

Every finding cites a rule of Part 1 (or a GR recommendation). Severities:
    error  a rule is broken for certain
    check  a reader must decide (the linter cannot)
Exit code 0 when no file has an error, 1 when one does, 2 on bad input. With --base: see above.

The data comes from dictionary.json (made by build_dictionary.py from your PDF of the standard).
The standard has a copyright: dictionary.json stays in a folder of your user account (see paths.py)
and never goes into a commit.

A run with no error does not prove that a text is STE. The linter looks up each word, counts words,
and finds some verb forms. It does not know the meaning or the part of speech of a word in a sentence.
"""
import argparse
import collections
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from paths import DICT_PATH  # noqa: E402

# Numbers from the standard (Part 1)
LIMIT_DESCRIPTIVE = 25   # rule 6.3 (also notes, rule 5.5, and vertical-list items, rule 8.4)
LIMIT_PROCEDURAL = 20    # rule 5.1
MAX_PARAGRAPH = 6        # rule 6.6
MAX_MULTIWORD = 3        # rule 2.1

SENT_OPEN, SENT_CLOSE = "", ""

# --------------------------------------------------------------------------------------------
# Word lists that are not dictionary data. Each list says where it comes from.
# --------------------------------------------------------------------------------------------

# Rule 8.6 item 2: a number and its unit are one word.
# Units of measurement and time (rule 1.5 category 9 gives hour, minute, second, month, year).
UNITS = {
    "ms", "s", "sec", "secs", "second", "seconds", "min", "mins", "minute", "minutes", "h", "hr",
    "hrs", "hour", "hours", "day", "days", "week", "weeks", "month", "months", "year", "years",
    "b", "byte", "bytes", "kb", "mb", "gb", "tb", "kib", "mib", "gib", "%", "percent",
    "kg", "g", "mg", "m", "cm", "mm", "km", "l", "ml", "hz", "khz", "mhz", "ghz", "v", "a", "w",
    "kw", "°c", "°f", "c", "f", "psi", "bar", "kpa", "degrees", "degree",
}
SPELLED_NUMBERS = set("""zero one two three four five six seven eight nine ten eleven twelve
thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty
seventy eighty ninety hundred thousand million billion half quarter third fourth fifth sixth
seventh eighth ninth tenth""".split())
# Known abbreviations with periods, so that the sentence splitter does not stop at them.
DOT_ABBR = {"e.g.", "i.e.", "etc.", "vs.", "cf.", "viz.", "approx.", "no.", "fig.", "inc.",
            "ltd.", "co.", "dr.", "mr.", "mrs.", "ms.", "st.", "jr.", "sr.", "al.", "a.m.",
            "p.m.", "u.s.", "min.", "max.", "ca.", "esp.", "dept.", "est."}
# GR-6: Latin abbreviations
LATIN_ABBR = {"e.g.", "i.e.", "etc.", "vs.", "cf.", "viz.", "et", "al.", "ca."}
# Rule 4.2: contractions. ('s after a noun is the possessive form, GR-8, and is permitted.)
CONTRACTION_RE = re.compile(r"(n['’]t|['’](re|ve|ll|d|m))$", re.I)
S_CONTRACTIONS = {"it's", "that's", "there's", "here's", "what's", "who's", "let's", "he's",
                  "she's", "where's", "how's", "when's", "why's", "this's"}
# GR-7 (and GR-3: a pronoun that is not in the dictionary is not permitted)
GENDER_WORDS = {"he", "she", "him", "her", "his", "hers", "himself", "herself", "man", "woman",
                "men", "women"}
# Verb forms of "to be" and "to have" (rule 3.2 forbids perfect and progressive tenses; rule 3.6
# restricts the passive). Modal verbs that make complex constructions (rule 3.4).
BE_FORMS = {"is", "are", "was", "were", "be", "been", "being", "am"}
HAVE_FORMS = {"has", "have", "had", "having"}
MODALS = {"can", "cannot", "could", "must", "will", "would", "shall", "should", "may", "might"}
# Rule 1.3: BY (prep) is a mathematical function word only (p. 182). Its STE examples follow
# these verbs or come before a quantity.
MATH_VERB_FORMS = {"divide", "divides", "divided", "multiply", "multiplies", "multiplied",
                   "increase", "increases", "increased", "decrease", "decreases", "decreased",
                   "subtract", "subtracts", "subtracted"}
SKIP_ADVERBS = {"not", "never", "also", "only", "then", "still", "already", "always", "usually",
                "just", "all", "both", "each", "now", "again", "first", "fully", "thus", "so"}
# Particles that make phrasal verbs (rule 9.3)
PARTICLES = {"up", "out", "off", "down", "back", "away", "over", "around"}
# Irregular English forms -> base word (so that a form of a verb or noun can be found).
IRREGULAR = {
    "been": "be", "being": "be", "am": "be", "gone": "go", "gotten": "get", "began": "begin",
    "begun": "begin", "brought": "bring", "built": "build", "bought": "buy", "chose": "choose",
    "chosen": "choose", "dealt": "deal", "drew": "draw", "drawn": "draw", "drove": "drive",
    "driven": "drive", "fed": "feed", "fought": "fight", "forgot": "forget",
    "forgotten": "forget", "grew": "grow", "grown": "grow", "hid": "hide", "hidden": "hide",
    "laid": "lay", "led": "lead", "left": "leave", "lent": "lend", "lost": "lose",
    "meant": "mean", "met": "meet", "paid": "pay", "ran": "run", "rode": "ride",
    "ridden": "ride", "rose": "rise", "risen": "rise", "said": "say", "sold": "sell",
    "shot": "shoot", "slept": "sleep", "spent": "spend", "stood": "stand", "stole": "steal",
    "stolen": "steal", "struck": "strike", "swept": "sweep", "took": "take", "taken": "take",
    "taught": "teach", "tore": "tear", "torn": "tear", "threw": "throw", "thrown": "throw",
    "understood": "understand", "woke": "wake", "woken": "wake", "won": "win",
    "withdrew": "withdraw", "withdrawn": "withdraw", "rewrote": "rewrite",
    "rewritten": "rewrite", "overwrote": "overwrite", "overwritten": "overwrite",
    "undid": "undo", "undone": "undo", "dug": "dig", "fled": "flee", "flew": "fly",
    "flown": "fly", "forbade": "forbid", "forbidden": "forbid", "froze": "freeze",
    "arose": "arise", "arisen": "arise", "bore": "bear", "borne": "bear", "beaten": "beat",
    "bitten": "bite", "lit": "light", "proven": "prove", "sought": "seek", "shown": "show",
    "spoke": "speak", "spoken": "speak", "spun": "spin", "stuck": "stick", "swung": "swing",
    "woven": "weave", "wove": "weave", "wrung": "wring", "mistook": "mistake",
    "mistaken": "mistake", "overran": "overrun", "outgrown": "outgrow", "rebuilt": "rebuild",
    "resent": "resend", "reran": "rerun", "rerun": "rerun", "upheld": "uphold",
    "children": "child", "men": "man", "women": "woman", "indices": "index",
    "analyses": "analysis", "criteria": "criterion", "phenomena": "phenomenon",
}
IRREGULAR_PARTICIPLES = {k for k, v in IRREGULAR.items() if v not in
                         ("child", "man", "woman", "index", "analysis", "criterion", "phenomenon")}
IRREGULAR_PARTICIPLES |= {"put", "set", "cut", "hit", "let", "shut", "split", "spread", "read",
                          "run", "come", "become", "made", "done", "given", "known", "found",
                          "sent", "kept", "held", "seen", "written", "broken", "told", "thought",
                          "caught", "felt", "heard", "hung", "worn", "wound", "frozen", "fallen",
                          "blown", "bent", "bled", "got", "had", "overridden", "shaken",
                          "unwound"}
ED_NOT_PARTICIPLE = {"need", "speed", "feed", "seed", "embed", "indeed", "proceed", "exceed",
                     "succeed", "shed", "hundred", "kindred", "bed", "red", "wed", "bred",
                     "breed", "deed", "weed", "heed", "greed", "reed", "steed", "creed", "led",
                     "fled", "sled", "bled"}
# Words that act like determiners; they end a multi-word noun (rule 2.1 heuristic).
DETERMINER_LIKE = {"same", "other", "each", "all", "some", "any", "many", "more", "most", "much",
                   "few", "several", "only", "first", "last", "next", "this", "these", "that",
                   "those", "no", "every", "its", "their", "our", "your", "a", "an", "the",
                   "own", "such", "both", "either", "neither", "another"}
# Rule 1.14: British spellings -> American. Used only as hints, after the dictionary lookup.
BRITISH = [(r"our$", "or"), (r"ise$", "ize"), (r"ised$", "ized"), (r"ises$", "izes"),
           (r"ising$", "izing"), (r"isation$", "ization"), (r"yse$", "yze"), (r"tre$", "ter"),
           (r"ogue$", "og"), (r"ence$", "ense"), (r"lled$", "led"), (r"lling$", "ling"),
           (r"ours$", "ors"), (r"oured$", "ored")]
BRITISH_WORDS = {"colour", "behaviour", "favour", "honour", "labour", "neighbour", "centre",
                 "metre", "litre", "fibre", "licence", "defence", "offence", "catalogue",
                 "dialogue", "analyse", "organise", "recognise", "realise", "prioritise",
                 "minimise", "maximise", "optimise", "normalise", "serialise", "initialise",
                 "authorise", "customise", "standardise", "summarise", "cancelled",
                 "cancelling", "travelled", "modelling", "labelled", "signalling",
                 "grey", "programme", "artefact", "judgement", "aluminium", "tyre"}
# Rule 1.3: an approved word has only its approved meaning. The dictionary marks some words that
# have other meanings ("For other meanings, use:"), but most approved words have one physical
# meaning and no such note (KILL: to cause death). Software text often gives these words a
# figurative meaning that is not approved. This list (not dictionary data) names approved words
# and that software meaning; the linter gives a check, because it cannot know the meaning.
# A word here that is not approved in the dictionary has no effect.
SOFTWARE_SENSES = {
    "kill": "to stop a process", "fire": "to start an alert, an event, or a job",
    "hit": "to arrive at a limit, or to send a request to a service",
    "push": "to send code or messages to a remote system",
    "pull": "to get code or messages from a remote system",
    "freeze": "to stop all changes", "soak": "a long test under load",
    "smoke": "a short test of the basic functions", "drop": "a decrease, or a loss of data",
    "hang": "to stop and not respond", "flush": "to write buffered data to storage",
    "break": "to cause a defect, or to stop working", "burn": "to use a budget or a quota",
    "hot": "frequently used", "cold": "not yet loaded or started", "warm": "loaded and ready",
    "live": "in use in production", "leak": "a loss of memory or data",
    "bypass": "to go around a check or a rule", "override": "to replace a value or a setting",
    "cut": "to make a release, or to make smaller", "drain": "to let work finish and stop new work",
    "patch": "a change to software", "head": "the newest commit", "loop": "code that repeats",
    "slot": "a period of time or a position in a schedule", "touch": "to change a file or a record",
    "lock": "to prevent other changes to data", "exit": "the end of a process",
    "listen": "to wait for network connections", "ground": "to give a reason for",
    "heavy": "with much load or use", "light": "with little load or use",
    "dry": "with no effect (a dry run)", "hard": "fixed, that cannot change",
    "soft": "that can change or be undone", "park": "to put a job or a task on hold",
}


# --------------------------------------------------------------------------------------------
# Dictionary
# --------------------------------------------------------------------------------------------

def plural_of(word):
    if re.search(r"[^aeiou]y$", word):
        return word[:-1] + "ies"
    if re.search(r"(s|x|z|ch|sh)$", word):
        return word + "es"
    return word + "s"


def deinflect(t):
    """Possible (base, kind) pairs for an inflected word. kind: s (plural or 3rd person),
    ed, ing, er, est, irr (irregular form)."""
    out = []
    n = len(t)
    if t in IRREGULAR:
        out.append((IRREGULAR[t], "irr"))
    if n > 4 and t.endswith("ies"):
        out.append((t[:-3] + "y", "s"))
    if n > 3 and t.endswith("es"):
        out.append((t[:-2], "s"))
    if n > 3 and t.endswith("ves"):
        out += [(t[:-3] + "f", "s"), (t[:-3] + "fe", "s")]
    if n > 2 and t.endswith("s") and not t.endswith("ss") and not t.endswith("us") and not t.endswith("is"):
        out.append((t[:-1], "s"))
    if n > 4 and t.endswith("ied"):
        out.append((t[:-3] + "y", "ed"))
    if n > 3 and t.endswith("ed"):
        out += [(t[:-2], "ed"), (t[:-1], "ed")]
        if n > 4 and t[-3] == t[-4]:
            out.append((t[:-3], "ed"))
    if n > 4 and t.endswith("ing"):
        b = t[:-3]
        out += [(b, "ing"), (b + "e", "ing")]
        if len(b) > 2 and b[-1] == b[-2]:
            out.append((b[:-1], "ing"))
        if b.endswith("y"):
            out.append((b[:-1] + "ie", "ing"))
    if n > 3 and t.endswith("er"):
        out += [(t[:-2], "er"), (t[:-1], "er")]
        if n > 4 and t[-3] == t[-4]:
            out.append((t[:-3], "er"))
        if t.endswith("ier"):
            out.append((t[:-3] + "y", "er"))
    if n > 4 and t.endswith("est"):
        out += [(t[:-3], "est"), (t[:-2], "est")]
        if n > 5 and t[-4] == t[-5]:
            out.append((t[:-4], "est"))
        if t.endswith("iest"):
            out.append((t[:-4] + "y", "est"))
    return out


KIND_POS = {"s": {"n", "v"}, "ed": {"v"}, "ing": {"v"}, "er": {"adj"}, "est": {"adj"},
            "irr": {"v", "n"}}


def entry_keys(e):
    """Lookup keys (lower case) for a dictionary entry. Headwords such as 'case (in case of)'
    and 'so (that)' give a phrase key."""
    hw = e["headword"]
    m = re.match(r"^(.+?)\s*\((.*)\)$", hw)
    if m:
        word, inner = m.group(1).strip().lower(), m.group(2).strip().lower()
        if inner.startswith("or "):
            return [word, inner[3:].strip()]
        if inner == "prefix":
            return []
        if re.search(rf"\b{re.escape(word)}\b", inner):
            return [inner]
        return [f"{word} {inner}"]
    if "..." in hw or "…" in hw:
        return []
    return [hw.lower()]


class Lexicon:
    def __init__(self, data):
        self.entries = data["entries"]
        self.by_key = collections.defaultdict(list)
        self.forms = collections.defaultdict(list)     # form -> [entry]
        self.phrases = collections.defaultdict(list)   # tuple of words -> [entry]
        self.phrase_forms = collections.defaultdict(list)
        self.verb_bases = set()
        self.participles = set(IRREGULAR_PARTICIPLES)
        for e in self.entries:
            for k in entry_keys(e):
                if " " in k:
                    self.phrases[tuple(k.split())].append(e)
                else:
                    self.by_key[k].append(e)
                    if e["pos"] == "v":
                        self.verb_bases.add(k)
            for f in e["forms"]:
                fl = f.lower()
                if " " in fl:
                    self.phrase_forms[tuple(fl.split())].append(e)
                else:
                    self.forms[fl].append(e)
            if e["pos"] == "v" and e["approved"] and len(e["forms"]) >= 3:
                self.participles.add(e["forms"][2].lower())
        self.max_phrase = max((len(p) for p in list(self.phrases) + list(self.phrase_forms)), default=1)
        cats = data.get("categories", {})
        self.tn_examples = collections.defaultdict(list)
        self.tv_examples = collections.defaultdict(list)
        for c in cats.get("technical_nouns", []):
            for x in c["examples"]:
                self.tn_examples[x.lower()].append(f"rule 1.5 category {c['category']} ({c['title']})")
        for c in cats.get("technical_verbs", []):
            for x in c["examples"]:
                self.tv_examples[x.lower()].append(f"rule 1.12 category {c['category']} ({c['title']})")

    # -- one word ----------------------------------------------------------------------------
    def candidates(self, t):
        """All (entry, how) pairs that can explain the word t (lower case)."""
        out = []
        for e in self.by_key.get(t, []):
            out.append((e, "head"))
        for e in self.forms.get(t, []):
            out.append((e, "form"))
        for base, kind in deinflect(t):
            for e in self.by_key.get(base, []):
                if e["pos"] in KIND_POS[kind] and not (kind in ("er", "est") and len(base) < 3):
                    out.append((e, kind))
        return out

    def is_verb_form(self, t):
        if t in self.forms and any(e["pos"] == "v" for e in self.forms[t]):
            return True
        if t in self.verb_bases:
            return True
        return any(e["pos"] == "v" for e, how in self.candidates(t) if how in ("s", "ed", "irr", "ing"))

    def pos_set(self, t):
        return {e["pos"] for e, how in self.candidates(t) if e["pos"]}


def summarize_entry(e):
    """One line that shows a dictionary entry to the reader."""
    hw = f"{e['headword']} ({e['pos']})" if e["pos"] else e["headword"]
    if e["approved"]:
        s = f"{hw} approved: {e['meaning'] or ''}".strip()
        if e["forms"]:
            s += f" [forms: {', '.join(e['forms'])}]"
        restricted = [a["text"] for a in e["alternatives"] if a.get("text")]
        if restricted:
            s += f" [for other meanings use: {'; '.join(restricted)}]"
    else:
        alts = [a["text"] or a.get("construction") or "a different construction"
                for a in e["alternatives"]]
        s = f"{hw} not approved; alternatives: {'; '.join(alts) if alts else 'none listed'}"
    if e["help"]:
        notes = [h for h in e["help"] if not re.search(r"use\s*:\s*$", h)]
        if notes:
            s += f" [help: {' '.join(notes)}]"
    return s + f" (p. {e['page']})"


# --------------------------------------------------------------------------------------------
# Glossary and term list
# --------------------------------------------------------------------------------------------

class Claims:
    """Technical names claimed by the user (term list) or by a glossary file."""

    def __init__(self):
        self.terms = []   # (tuple of words, case_sensitive, category, note, source)

    def add(self, term, category, note, source):
        words = term.split()
        if not words:
            return
        cs = any(c.isupper() for c in term)
        variants = {term}
        # A glossary headword has a capital only because it starts the entry ("Release note",
        # "Build server"); the glossary writes it in lower case in running text. For a multi-word
        # glossary term whose other words are all lower case, accept a lower-case first letter too.
        if source == "glossary" and len(words) > 1 and words[0][:1].isupper() and words[0][1:].islower() \
                and all(w.islower() for w in words[1:]):
            variants.add(" ".join([words[0].lower()] + words[1:]))
        last = words[-1]
        if re.match(r"^[A-Za-z]", last):
            for v in list(variants):
                vw = v.split()
                variants.add(" ".join(vw[:-1] + [plural_of(last)]))
        for v in variants:
            self.terms.append((tuple(v.split()), cs, category, note, source))
        self.terms.sort(key=lambda x: -len(x[0]))

    @staticmethod
    def strip_possessive(a):
        """Server's -> Server, Users' -> Users (GR-8: the possessive form is permitted)."""
        a2 = a.replace("’", "'")
        if a2.endswith("'s") and len(a2) > 2:
            return a[:-2]
        if a2.endswith("'") and len(a2) > 2:
            return a[:-1]
        return a

    def match(self, words, i, sentence_start):
        """Longest claimed term that starts at word index i. Returns (length, term record).
        The last word of the text can carry a possessive ending (Server's, Users')."""
        for tw, cs, cat, note, src in self.terms:
            n = len(tw)
            if i + n > len(words):
                continue
            ok = True
            for k in range(n):
                a, b = words[i + k], tw[k]
                if k == n - 1 and a != b:
                    a = self.strip_possessive(a)
                if cs:
                    if a == b:
                        continue
                    if k == 0 and sentence_start and a[:1].lower() == b[:1].lower() and a[1:] == b[1:]:
                        continue
                    ok = False
                    break
                if a.lower() != b.lower():
                    ok = False
                    break
            if ok:
                return n, {"term": " ".join(tw), "category": cat, "note": note, "source": src}
        return 0, None


def load_glossary(claims, path, exclude=()):
    """Claim each bold term of a Markdown glossary (four words at most) as a company technical noun.
    A bold text of `exclude` (each mix of capital letters) is not a term: it is bold for emphasis."""
    path = pathlib.Path(path)
    skip = {x.strip().lower() for x in exclude}
    n = 0
    for m in re.finditer(r"\*\*([^*]+?)\*\*", path.read_text()):
        term = m.group(1).strip().rstrip(":")
        if term and len(term.split()) <= 4 and term.lower() not in skip:
            claims.add(term, "TN rule 1.5/1.8 (company term)", f"{path.name} bold term", "glossary")
            n += 1
    return n


def load_allow(claims, path):
    n = 0
    for i, line in enumerate(pathlib.Path(path).read_text().splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 2 or not parts[1].strip():
            raise SystemExit(f"{path}:{i}: expected 'term<TAB>category[<TAB>note]'")
        claims.add(parts[0].strip(), parts[1].strip(), parts[2].strip() if len(parts) > 2 else "",
                   "allow-list")   # the source of a term list in the JSON output: do not change it
        n += 1
    return n


# --------------------------------------------------------------------------------------------
# Markdown to text blocks, with the source line of every character
# --------------------------------------------------------------------------------------------

class MStr:
    """A string with the source line number of each character."""

    def __init__(self, s, lines):
        assert len(s) == len(lines)
        self.s, self.ln = s, lines

    @classmethod
    def of(cls, s, line):
        return cls(s, [line] * len(s))

    def __add__(self, other):
        return MStr(self.s + other.s, self.ln + other.ln)

    def sub(self, pattern, fn, flags=0):
        out_s, out_l, pos = [], [], 0
        for m in re.finditer(pattern, self.s, flags):
            out_s.append(self.s[pos:m.start()])
            out_l.extend(self.ln[pos:m.start()])
            rep = fn(m)
            if isinstance(rep, MStr):
                out_s.append(rep.s)
                out_l.extend(rep.ln)
            else:
                line = self.ln[m.start()] if m.start() < len(self.ln) else (self.ln[-1] if self.ln else 0)
                out_s.append(rep)
                out_l.extend([line] * len(rep))
            pos = m.end()
        out_s.append(self.s[pos:])
        out_l.extend(self.ln[pos:])
        return MStr("".join(out_s), out_l)

    def slice(self, a, b):
        return MStr(self.s[a:b], self.ln[a:b])


class Block:
    def __init__(self, kind, line, **kw):
        self.kind = kind            # heading, para, item, cell
        self.line = line
        self.parts = []             # list of MStr (one per source line)
        self.__dict__.update(kw)

    def text(self):
        out = MStr("", [])
        for i, p in enumerate(self.parts):
            if i:
                out = out + MStr.of(" ", p.ln[0] if p.ln else self.line)
            out = out + p
        return out


LIST_RE = re.compile(r"^(\s*)([-*+]|\d{1,9}[.)])(\s+|$)(.*)$")
TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")


def blank_out(text):
    """Remove front matter, fenced code, HTML comments, and the attribution line of Claude Code,
    keeping line numbers. The hook does not examine that line (see clean in guard.py)."""
    def blank(m):
        return re.sub(r"[^\n]", " ", m.group(0))
    text = re.sub(r"<!--.*?-->", blank, text, flags=re.S)
    lines = text.split("\n")
    if lines and lines[0].strip() == "---":
        for j in range(1, len(lines)):
            if lines[j].strip() in ("---", "..."):
                for k in range(0, j + 1):
                    lines[k] = ""
                break
    fence = None
    for i, ln in enumerate(lines):
        m = re.match(r"^\s{0,3}(`{3,}|~{3,})", ln)
        if fence:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
                fence = None
            lines[i] = ""
        elif m:
            fence = m.group(1)
            lines[i] = ""
        elif ln.strip().startswith("\U0001F916 Generated with"):
            lines[i] = ""
    return lines


def parse_blocks(text):
    lines = blank_out(text)
    blocks = []
    cur = None
    list_id = 0
    in_list = False
    prev_blank = True
    i = 0
    while i < len(lines):
        raw = lines[i]
        ln = i + 1
        line = raw
        # block quotes: strip the markers and keep the text
        bq = re.match(r"^\s{0,3}(>\s?)+", line)
        if bq:
            line = line[bq.end():]
        if not line.strip():
            if cur is not None and cur.kind in ("para", "heading"):
                cur = None
            if cur is not None and cur.kind == "item":
                cur = None
            prev_blank = True
            i += 1
            continue
        # indented code (4 spaces) after a blank line, outside a list
        if prev_blank and not in_list and re.match(r"^( {4}|\t)", line) and not bq:
            prev_blank = False
            i += 1
            continue
        h = re.match(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if h:
            cur = Block("heading", ln, level=len(h.group(1)))
            cur.parts.append(MStr.of(h.group(2), ln))
            blocks.append(cur)
            cur = None
            in_list = False
            prev_blank = False
            i += 1
            continue
        if re.match(r"^\s{0,3}([-*_])(\s*\1){2,}\s*$", line):
            # thematic break, or a setext heading underline after a paragraph line
            if line.strip().startswith("-") and cur is not None and cur.kind == "para" and len(cur.parts) == 1:
                cur.kind = "heading"
                cur = None
            else:
                cur = None
            prev_blank = False
            i += 1
            continue
        if re.match(r"^\s{0,3}=+\s*$", line) and cur is not None and cur.kind == "para" and len(cur.parts) == 1:
            cur.kind = "heading"
            cur = None
            i += 1
            continue
        if re.match(r"^\s{0,3}\[[^\]]+\]:\s*\S+", line):
            i += 1
            continue
        # tables
        if "|" in line and i + 1 < len(lines) and TABLE_SEP_RE.match(lines[i + 1]) and not TABLE_SEP_RE.match(line):
            row_no = 0
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                if not TABLE_SEP_RE.match(lines[i]):
                    cells = split_table_row(lines[i])
                    for c_text, c_off in cells:
                        b = Block("cell", i + 1, header=(row_no == 0))
                        b.parts.append(MStr.of(c_text, i + 1))
                        if c_text.strip():
                            blocks.append(b)
                    row_no += 1
                i += 1
            cur = None
            in_list = False
            prev_blank = False
            continue
        lm = LIST_RE.match(line)
        if lm and (lm.group(4).strip() or True):
            indent = len(lm.group(1))
            if not in_list:
                list_id += 1
                in_list = True
            content = lm.group(4)
            content = re.sub(r"^\[[ xX]\]\s+", "", content)
            cur = Block("item", ln, list_id=list_id, indent=indent, marker=lm.group(2))
            cur.parts.append(MStr.of(content, ln))
            blocks.append(cur)
            prev_blank = False
            i += 1
            continue
        # plain text line
        text_line = line.strip()
        if cur is not None and cur.kind in ("para", "item") and not prev_blank:
            cur.parts.append(MStr.of(text_line, ln))
        else:
            if in_list and prev_blank and re.match(r"^\s{2,}", line) and blocks and blocks[-1].kind in ("item", "para"):
                # a paragraph inside a list item
                cur = Block("para", ln, in_item=True, list_id=list_id)
            else:
                # a run-in heading: a bold label at the start of a paragraph ("**Change 2026-11-07.**
                # text"). It is a heading (rule 8.6 item 6), not a sentence of the paragraph.
                rh = re.match(r"^\*\*([^*]{1,80}?[.:])\*\*\s+(\S.*)$", text_line)
                if rh:
                    hb = Block("heading", ln, level=0)
                    hb.parts.append(MStr.of(rh.group(1), ln))
                    blocks.append(hb)
                    text_line = rh.group(2)
                cur = Block("para", ln, list_id=None)
                in_list = False
            cur.parts.append(MStr.of(text_line, ln))
            blocks.append(cur)
        prev_blank = False
        i += 1
    return blocks


def split_table_row(line):
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    cells, buf, k = [], "", 0
    in_code = False
    while k < len(s):
        ch = s[k]
        if ch == "`":
            in_code = not in_code
        if ch == "\\" and k + 1 < len(s) and s[k + 1] == "|":
            buf += "|"
            k += 2
            continue
        if ch == "|" and not in_code:
            cells.append((buf.strip(), 0))
            buf = ""
        else:
            buf += ch
        k += 1
    cells.append((buf.strip(), 0))
    return cells


def clean_inline(ms, specials):
    """Markdown inline syntax to plain text. Code spans and URLs become sentinels that the
    tokenizer reads as one word each; their text goes to `specials`."""
    def add(kind, text, line):
        specials.append({"kind": kind, "text": text, "line": line})
        return f"{SENT_OPEN}{len(specials) - 1}{SENT_CLOSE}"

    ms = ms.sub(r"(`+)(.+?)\1", lambda m: add("code", m.group(2).strip(), ms.ln[m.start()]), re.S)
    ms = ms.sub(r"<(https?://[^>\s]+|mailto:[^>\s]+)>", lambda m: add("url", m.group(1), ms.ln[m.start()]))
    ms = ms.sub(r"\\([\\`*_{}\[\]()#+\-.!|>~])", lambda m: m.group(1))
    ms = ms.sub(r"!\[([^\]]*)\]\([^)]*\)", lambda m: m.group(1))
    # links: keep the link text, drop the target
    for _ in range(2):
        ms = ms.sub(r"\[([^\[\]]*)\]\((?:[^()\s]|\([^()]*\))*(?:\s+\"[^\"]*\")?\)", lambda m: m.group(1))
        ms = ms.sub(r"\[([^\[\]]+)\]\[[^\]]*\]", lambda m: m.group(1))
    ms = ms.sub(r"\[\^[^\]]+\]", lambda m: "")
    ms = ms.sub(r"\b(?:https?://|www\.)[^\s<>()\[\]]*[^\s<>()\[\].,;:!?'\"]", lambda m: add("url", m.group(0), ms.ln[m.start()]))
    ms = ms.sub(r"</?[A-Za-z][^>]*>", lambda m: " ")
    ms = ms.sub(r"&(amp|lt|gt|nbsp|mdash|ndash|quot|#39);", lambda m: {
        "amp": "&", "lt": "<", "gt": ">", "nbsp": " ", "mdash": "—", "ndash": "–",
        "quot": '"', "#39": "'"}[m.group(1)])
    ms = ms.sub(r"~~", lambda m: "")
    # emphasis markers: * and _ that are not inside a word
    ms = ms.sub(r"(?<![\w*])[*_]{1,3}(?=\S)|(?<=\S)[*_]{1,3}(?![\w*])", lambda m: "")
    return ms


# --------------------------------------------------------------------------------------------
# Tokens
# --------------------------------------------------------------------------------------------

class Tok:
    __slots__ = ("text", "kind", "line", "start", "end", "depth", "quoted", "special", "res",
                 "low", "claim", "sstart", "unit", "prev_low")

    def __init__(self, text, kind, line, start, end):
        self.text, self.kind, self.line, self.start, self.end = text, kind, line, start, end
        self.depth = 0
        self.quoted = False
        self.special = None
        self.res = None
        self.low = text.lower()
        self.claim = None
        self.sstart = False
        self.unit = None
        self.prev_low = ""

    def is_word(self):
        return self.kind not in ("punct",)

    def __repr__(self):
        return f"Tok({self.text!r},{self.kind},L{self.line})"


LEAD_PUNCT = "([{\"“‘'*"
TRAIL_PUNCT = ")]}\"”’'.,;:!?*…"
PATH_EXT = r"(md|mdx|ts|tsx|js|mjs|cjs|jsx|json|ya?ml|sql|py|sh|toml|txt|html|css|lock|env|local|example|png|svg|pdf|csv|xml|eml|go|rs|rb|java|log|ini|cfg|conf)"


def classify_core(core, specials):
    m = re.fullmatch(f"{SENT_OPEN}(\\d+){SENT_CLOSE}", core)
    if m:
        return specials[int(m.group(1))]["kind"]
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}(T[\d:.]+Z?)?", core):
        return "date"
    if re.fullmatch(r"#\d+", core):
        return "ref"
    if re.fullmatch(r"[vV]?\d[\d.,:]*(st|nd|rd|th|x|ms|s|m|h|d|k|K|kB|KB|MB|GB|TB|%)?", core):
        return "num"
    if re.fullmatch(r"\d+[\d.,]*-[A-Za-z][A-Za-z-]*", core):
        return "numword"
    if core.lower() in DOT_ABBR or re.fullmatch(r"(?:[A-Za-z]\.){2,}", core):
        return "abbr"
    if re.fullmatch(r"[A-Za-z][A-Za-z]*(?:['’][A-Za-z]+)*(?:[-–][A-Za-z]+(?:['’][A-Za-z]+)*)*['’]?", core):
        return "word"
    if re.fullmatch(r"[A-Za-z][A-Za-z'’-]*(?:/[A-Za-z][A-Za-z'’-]*){1,3}", core) and not re.search(
            r"\.\w", core):
        return "slashword"
    if ("/" in core and re.search(r"[\w.]", core)) or re.fullmatch(rf"\.?[\w@~-]+(\.[\w@~-]+)*\.{PATH_EXT}", core) \
            or re.fullmatch(r"\.[A-Za-z][\w.-]*", core):
        return "path"
    if re.search(r"[A-Za-z]", core) and re.search(r"\d", core):
        return "id"
    if re.search(r"[A-Za-z]", core) and re.search(r"[._:@]", core):
        return "id"
    if re.search(r"[A-Za-z]{2,}", core) and re.search(r"[a-z][A-Z]", core):
        return "id"
    if core in ("&", "+", "=", "<", ">", "→", "->", "<=", ">=", "×", "±", "~", "≈", "*", "^", "|"):
        return "symbol"
    if re.search(r"[A-Za-z0-9]", core):
        return "id"
    return "punct"


def tokenize(ms, specials):
    s = ms.s
    toks = []
    for m in re.finditer(r"\S+", s):
        a, b = m.start(), m.end()
        chunk = s[a:b]
        # split at em dashes (and en dashes between letters)
        pieces = []
        last = 0
        for dm in re.finditer(r"—|(?<=[A-Za-z])–(?=[A-Za-z])|--", chunk):
            pieces.append((last, dm.start()))
            pieces.append((dm.start(), dm.end()))
            last = dm.end()
        pieces.append((last, len(chunk)))
        for pa, pb in pieces:
            if pa >= pb:
                continue
            sub = chunk[pa:pb]
            base = a + pa
            if sub in ("—", "–", "--"):
                toks.append(Tok(sub, "punct", ms.ln[base], base, base + len(sub)))
                continue
            # leading punctuation
            i = 0
            while i < len(sub) and sub[i] in LEAD_PUNCT:
                toks.append(Tok(sub[i], "punct", ms.ln[base + i], base + i, base + i + 1))
                i += 1
            j = len(sub)
            trail = []
            while j > i and sub[j - 1] in TRAIL_PUNCT:
                core = sub[i:j]
                if sub[j - 1] == "." and (core.lower() in DOT_ABBR or re.fullmatch(r"(?:[A-Za-z]\.){2,}", core)):
                    break
                if sub[j - 1] == ")" and core.endswith("(s)"):
                    break
                if sub[j - 1] in "'’" and re.search(r"[A-Za-z]s$", sub[i:j - 1]) and (j - 1 - i) > 1 and sub[i] not in "'‘":
                    # plural possessive (Users') -- keep the apostrophe with the word
                    break
                trail.insert(0, (j - 1, sub[j - 1]))
                j -= 1
            core = sub[i:j]
            if core.endswith("(s)") and len(core) > 3:
                core_kind_text = core
            if core:
                kind = classify_core(core.replace("(s)", "") if core.endswith("(s)") else core, specials)
                t = Tok(core, kind, ms.ln[base + i], base + i, base + j)
                if kind in ("code", "url"):
                    t.special = specials[int(re.search(r"\d+", core).group(0))]
                    t.text = t.special["text"]
                    t.low = t.text.lower()
                toks.append(t)
            for k, ch in trail:
                toks.append(Tok(ch, "punct", ms.ln[base + k], base + k, base + k + 1))
    return toks


def mark_structure(toks):
    """Set parenthesis depth and quoted spans on the tokens."""
    depth = 0
    for t in toks:
        if t.text in ("(", "["):
            t.depth = depth
            depth += 1
            continue
        if t.text in (")", "]"):
            depth = max(0, depth - 1)
            t.depth = depth
            continue
        t.depth = depth
    # double quotes (curly or straight), only when balanced in the block
    opens = [i for i, t in enumerate(toks) if t.text in ("“", '"')]
    if all(toks[i].text == '"' for i in opens) and len(opens) % 2 == 0:
        pairs = [(opens[k], opens[k + 1]) for k in range(0, len(opens), 2)]
    else:
        pairs = []
        stack = []
        for i, t in enumerate(toks):
            if t.text == "“":
                stack.append(i)
            elif t.text == "”" and stack:
                pairs.append((stack.pop(), i))
    for a, b in pairs:
        for k in range(a + 1, b):
            toks[k].quoted = (a, b)


# --------------------------------------------------------------------------------------------
# Sentences
# --------------------------------------------------------------------------------------------

def split_sentences(toks, start_depth=0):
    """Split tokens (all at depth >= start_depth) into sentences at '.', '!', '?' on depth
    start_depth. A colon does not end a sentence here (rule 8.4: only before a vertical list,
    and a list item is its own block)."""
    sents, cur = [], []
    n = len(toks)
    i = 0
    while i < n:
        t = toks[i]
        cur.append(t)
        end = False
        if t.kind == "punct" and t.text in (".", "!", "?") and t.depth == start_depth and not t.quoted:
            end = True
        elif t.kind == "abbr" and t.low in ("etc.",) and t.depth == start_depth:
            nxt = next((x for x in toks[i + 1:] if x.kind != "punct"), None)
            end = nxt is not None and nxt.text[:1].isupper()
        if end:
            # keep closing quotes and brackets with the sentence
            while i + 1 < n and toks[i + 1].kind == "punct" and toks[i + 1].text in ("”", '"', "’", ")", "]") and toks[i + 1].depth <= start_depth:
                i += 1
                cur.append(toks[i])
            nxt = toks[i + 1] if i + 1 < n else None
            if nxt is None or nxt.text[:1].isupper() or nxt.text[:1].isdigit() or nxt.kind in (
                    "code", "url", "path", "ref", "date", "num", "id") or nxt.text in ("(", "“", '"', "*", "-", "["):
                sents.append(cur)
                cur = []
        i += 1
    if cur:
        sents.append(cur)
    return [s for s in sents if any(x.kind != "punct" for x in s)]


def paren_groups(sent, depth):
    """Top-level parenthesis groups of a sentence: list of (open_index, close_index)."""
    groups = []
    i = 0
    while i < len(sent):
        t = sent[i]
        if t.text in ("(", "[") and t.depth == depth:
            j = i + 1
            while j < len(sent) and not (sent[j].text in (")", "]") and sent[j].depth == depth):
                j += 1
            groups.append((i, min(j, len(sent) - 1)))
            i = j + 1
            continue
        i += 1
    return groups


# --------------------------------------------------------------------------------------------
# The linter
# --------------------------------------------------------------------------------------------

class Finding(dict):
    pass


class Linter:
    def __init__(self, lex, claims, levels=None):
        self.lex = lex
        self.claims = claims
        self.levels = levels   # from make_levels(); None keeps each severity

    def lint_file(self, path):
        text = pathlib.Path(path).read_text()
        self.findings = []
        self.sentences = []
        self.claimed = collections.OrderedDict()
        self.word_results = []
        specials = []
        blocks = parse_blocks(text)
        prepared = []
        for b in blocks:
            ms = clean_inline(b.text(), specials)
            toks = tokenize(ms, specials)
            mark_structure(toks)
            prepared.append((b, ms, toks))
        for idx, (b, ms, toks) in enumerate(prepared):
            self.lint_block(b, ms, toks)
        self.list_checks(prepared)
        return self.report(path)

    # -- findings ------------------------------------------------------------------------------
    def add(self, line, severity, rule, ftype, message, word=None, end_line=None, **extra):
        f = Finding(line=line, severity=severity, rule=rule, type=ftype, message=message)
        if word is not None:
            f["word"] = word
        if end_line and end_line != line:
            f["end_line"] = end_line
        f.update(extra)
        self.findings.append(f)

    def claim(self, text, category, source, line, note=""):
        key = (text, category)
        c = self.claimed.setdefault(key, {"term": text, "category": category, "source": source,
                                          "note": note, "count": 0, "lines": []})
        c["count"] += 1
        if line not in c["lines"]:
            c["lines"].append(line)

    # -- one block -------------------------------------------------------------------------------
    def lint_block(self, b, ms, toks):
        if not any(t.kind != "punct" for t in toks):
            return
        heading = b.kind == "heading" or (b.kind == "cell" and getattr(b, "header", False))
        # sentence starts (for capital letters)
        if heading:
            sents = [toks]
        else:
            sents = split_sentences(toks, 0)
        for s in sents:
            self.mark_sentence_starts(s, 0)
        self.classify_words(toks, heading)
        # punctuation and mechanical checks
        for t in toks:
            if t.kind == "punct" and t.text == ";":
                self.add(t.line, "error", "8.1", "semicolon",
                         "Semicolon: STE does not permit it. Write two sentences.")
        if heading:
            self.sentence_info(toks, b, kind="heading")
            return
        top_count = 0
        for s in sents:
            top_count += 1
            self.lint_sentence(s, b, depth=0)
        if b.kind == "para" and top_count > MAX_PARAGRAPH:
            self.add(b.line, "error", "6.6", "paragraph-length",
                     f"Paragraph has {top_count} sentences (maximum {MAX_PARAGRAPH}). Divide it.",
                     end_line=toks[-1].line)
        b.sentence_count = top_count

    def mark_sentence_starts(self, sent, depth):
        first = True
        for t in sent:
            if t.kind == "punct":
                if t.text in (":",) and t.depth == depth:
                    first = True   # a capital after a colon is not a sign of a proper noun
                continue
            if first:
                t.sstart = True
                first = False
        for a, z in paren_groups(sent, depth):
            inner = sent[a + 1:z]
            for s in split_sentences(inner, depth + 1):
                self.mark_sentence_starts(s, depth + 1)

    # -- words -------------------------------------------------------------------------------------
    def classify_words(self, toks, heading):
        words = [t for t in toks if t.kind != "punct"]
        for a, b in zip([None] + words[:-1], words):
            b.prev_low = a.low if a is not None else ""
        texts = [t.text for t in words]
        i = 0
        while i < len(words):
            t = words[i]
            if t.quoted:
                q = t.quoted
                span = [w for w in words if w.quoted == q]
                if t is span[0]:
                    text = " ".join(w.text for w in span)
                    self.claim(f"“{text}”", "quoted text, rule 1.5 category 10 / rule 8.6", "auto", t.line)
                for w in span:
                    w.res = {"status": "quoted"}
                i += len(span) if t is span[0] else 1
                continue
            # an upper-case word with a number or a reference: one identifier (ADR 004, PR #17)
            if (t.kind == "word" and t.text.isupper() and len(t.text) >= 2 and i + 1 < len(words)
                    and words[i + 1].kind in ("num", "ref") and not self.claims.match(texts, i, t.sstart)[0]):
                nx = words[i + 1]
                pair = f"{t.text} {nx.text}"
                cat = ("ADR identifier, rule 1.5 category 15 / rule 8.6" if t.text == "ADR"
                       else "alphanumeric identifier, rule 8.6 (category: reader to confirm, usually 15 or 19)")
                for w in (t, nx):
                    w.res = {"status": "claimed", "category": cat, "source": "auto"}
                self.claim(pair, cat, "auto", t.line)
                i += 2
                continue
            # claims: term list first, then glossary (both in self.claims, longest first)
            n, rec = self.claims.match(texts, i, t.sstart)
            if n and all(w.kind in ("word", "slashword", "id", "path", "numword", "abbr", "code", "num") for w in words[i:i + n]):
                for w in words[i:i + n]:
                    w.res = {"status": "claimed", "category": rec["category"], "source": rec["source"]}
                self.claim(" ".join(w.text for w in words[i:i + n]), rec["category"], rec["source"], t.line, rec["note"])
                i += n
                continue
            # dictionary phrases
            n, ents, approved_phrase = self.match_phrase(words, i)
            if n:
                span = words[i:i + n]
                phrase = " ".join(w.text for w in span)
                if approved_phrase:
                    for w in span:
                        w.res = {"status": "approved", "phrase": phrase}
                else:
                    alts = [summarize_entry(e) for e in ents]
                    for w in span:
                        w.res = {"status": "not approved", "phrase": phrase}
                    self.add(t.line, "error", "1.1", "not-approved",
                             f"“{phrase}” is not approved. " + " | ".join(alts), word=phrase,
                             entries=alts)
                    self.word_results.append(("not approved", phrase.lower(), t.line, alts))
                i += n
                continue
            self.classify_one(t, heading)
            i += 1

    def match_phrase(self, words, i):
        best = (0, None, False)
        for n in range(min(self.lex.max_phrase, len(words) - i), 1, -1):
            span = words[i:i + n]
            if any(w.kind not in ("word",) for w in span) or any(w.depth != span[0].depth for w in span):
                continue
            lows = tuple(w.low for w in span)
            ents = self.lex.phrases.get(lows, []) + self.lex.phrase_forms.get(lows, [])
            if not ents:
                # an inflected first word: "turns on", "carried out", "has to"
                for base, kind in deinflect(lows[0]) + [(IRREGULAR.get(lows[0], lows[0]), "irr")]:
                    if lows[0] in ("has", "had"):
                        base = "have"
                    cand = self.lex.phrases.get((base,) + lows[1:], [])
                    cand = [e for e in cand if e["pos"] == "v"]
                    if cand:
                        ents = cand
                        break
            if ents:
                # "the rear of the contact": after an article the first word is a noun, not
                # the start of the phrase "rear of (prep)"
                if i > 0 and words[i - 1].low in ("a", "an", "the", "this", "these", "its", "their") and all(e["pos"] in ("prep", "conj", "adv", None) for e in ents):
                    continue
                approved = any(e["approved"] for e in ents)
                return n, ents, approved
        # AS ... AS (approved construction): "as fast as"
        if words[i].low == "as" and i + 2 < len(words):
            for k in (2, 3):
                if i + k < len(words) and words[i + k].low == "as":
                    return 0, None, False
        return best

    def classify_one(self, t, heading):
        lex = self.lex
        kind = t.kind
        if kind in ("num", "date", "ref", "numword"):
            cat = {"num": "number, rule 1.5 category 9", "date": "date, rule 1.5 category 9",
                   "ref": "issue or PR reference (identifier), rule 1.5 category 15 / rule 8.6",
                   "numword": "number with a word, rule 1.5 category 9 / rule 8.7"}[kind]
            t.res = {"status": "claimed", "category": cat, "source": "auto"}
            self.claim(t.text, cat, "auto", t.line)
            return
        if kind in ("code", "url"):
            cat = ("identifier in a code span, rule 1.5 category 19" if kind == "code"
                   else "URL, rule 1.5 category 19 (not checked)")
            t.res = {"status": "claimed", "category": cat, "source": "auto"}
            self.claim(t.text, cat, "auto", t.line)
            return
        if kind == "path":
            t.res = {"status": "claimed", "category": "file path, rule 1.5 category 19", "source": "auto"}
            self.claim(t.text, "file path, rule 1.5 category 19", "auto", t.line)
            return
        if kind == "id":
            if re.fullmatch(r"ADR[- ]?\d+", t.text, re.I):
                cat = "ADR identifier, rule 1.5 category 15 / rule 8.6"
            else:
                cat = "alphanumeric identifier, rule 8.6 (category: reader to confirm, usually 19)"
            t.res = {"status": "claimed", "category": cat, "source": "auto"}
            self.claim(t.text, cat, "auto", t.line)
            return
        if kind == "abbr":
            if t.low in LATIN_ABBR:
                t.res = {"status": "latin"}
                self.add(t.line, "check", "GR-6", "latin-abbreviation",
                         f"“{t.text}” is a Latin abbreviation. STE recommends English words (for example, “for example”, “that is”, “and so on”).",
                         word=t.text)
            else:
                t.res = {"status": "claimed", "category": "abbreviation, rule 8.6", "source": "auto"}
                self.claim(t.text, "abbreviation, rule 8.6", "auto", t.line)
            return
        if kind == "symbol":
            t.res = {"status": "symbol"}
            if t.text == "&":
                self.add(t.line, "check", "1.1", "not-in-dictionary",
                         "“&” is a symbol, not a word in the dictionary. Use AND (conj).", word="&")
            return
        if kind == "slashword":
            parts = re.split(r"/", t.text)
            results = [self.lookup(p, t, heading, report=False) for p in parts]
            worst = max(results, key=lambda r: SEV_ORDER.get(r.get("severity"), 0))
            t.res = {"status": "slash", "parts": results}
            for p, r in zip(parts, results):
                if r.get("severity"):
                    self.emit_word(t, r, label=f"{p} (in “{t.text}”)")
            return
        # a word
        if t.low in ("et",):
            return
        r = self.lookup(t.text, t, heading)
        t.res = r
        if r.get("status") == "claimed" and r.get("auto"):
            self.claim(t.text, r["category"], "auto", t.line)
        if r.get("severity"):
            self.emit_word(t, r)

    def lookup(self, text, t, heading, report=True):
        """Classify one word (a hyphenated word is checked as a whole, then by its parts)."""
        lex = self.lex
        raw = text.replace("’", "'")
        low = raw.lower()
        # rule 4.2 contractions
        if CONTRACTION_RE.search(low) or low in S_CONTRACTIONS or low in ("can't", "won't", "cannot't"):
            return {"status": "contraction", "severity": "error", "rule": "4.2", "type": "contraction",
                    "message": f"“{text}” is a contraction. Write all the words in full."}
        possessive = False
        if low.endswith("'s"):
            low = low[:-2]
            possessive = True
        elif low.endswith("'") and len(low) > 2:
            low = low[:-1]
            possessive = True
        if low.endswith("(s)"):
            low = low[:-3]
        if low in GENDER_WORDS:
            return {"status": "gender", "severity": "error", "rule": "1.1, GR-7", "type": "gender-word",
                    "message": f"“{text}” is a gender-specific word. It is not in the dictionary and GR-7 says it is not permitted. Use a neutral word."}
        cap_mid = (not t.sstart) and not heading and text[:1].isupper()
        all_caps = len(re.sub(r"[^A-Za-z]", "", text)) >= 2 and text.upper() == text
        if "-" in low or "–" in low:
            whole = self.word_status(low, text, t, heading, cap_mid, all_caps)
            if whole["status"] != "not in dictionary":
                return whole
            parts = [p for p in re.split(r"[-–]", low) if p]
            if all(p in SPELLED_NUMBERS for p in parts):
                return {"status": "claimed", "category": "number, rule 1.5 category 9", "source": "auto", "auto": True}
            sub = [self.word_status(p, p, t, heading, False, False) for p in parts]
            bad = [(p, r) for p, r in zip(parts, sub) if r.get("severity")]
            if not bad:
                return {"status": "approved", "hyphenated": True}
            worst = max((r for p, r in bad), key=lambda r: SEV_ORDER[r["severity"]])
            msgs = "; ".join(f"“{p}”: {r['message']}" for p, r in bad)
            return {"status": "hyphenated", "severity": worst["severity"], "rule": worst["rule"],
                    "type": worst["type"],
                    "message": f"Hyphenated word “{text}” (counts as one word, rule 8.7); its parts: {msgs}",
                    "entries": sum((r.get("entries", []) for p, r in bad), [])}
        return self.word_status(low, text, t, heading, cap_mid, all_caps)

    def word_status(self, low, text, t, heading, cap_mid, all_caps):
        lex = self.lex
        cands = lex.candidates(low)
        ok, notok, unlisted = [], [], []
        for e, how in cands:
            if e["approved"]:
                if how in ("head", "form"):
                    ok.append((e, how))
                elif how == "s" and e["pos"] == "n":
                    ok.append((e, "plural"))
                elif how == "irr" and e["pos"] == "n":
                    ok.append((e, "plural"))
                else:
                    unlisted.append((e, how))
            else:
                notok.append((e, how))
        # an approved -ing word (OPENING, MISSING, DURING) is also the -ing form of a verb
        ing_verb = low.endswith("ing") and any(how == "ing" for e, how in cands)
        ok_entries = dedupe([e for e, h in ok])
        notok_entries = dedupe([e for e, h in notok])
        # unlisted forms that are also listed somewhere else are fine (USED is a form of USE)
        if ok:
            unlisted = [(e, h) for e, h in unlisted if e not in ok_entries and h != "s"]
        if ok_entries:
            same_pos = notok_entries and {e["pos"] for e in notok_entries} <= {e["pos"] for e in ok_entries} and not ing_verb
            if same_pos:
                ents = [summarize_entry(e) for e in ok_entries + notok_entries]
                return {"status": "approved (restricted meaning)", "severity": "check", "rule": "1.3",
                        "type": "restricted-meaning",
                        "message": f"“{text}” is approved with one meaning and not approved with another (same part of speech). Confirm the meaning here. " + " | ".join(ents),
                        "entries": ents}
            if notok_entries or (ing_verb and not any(e["pos"] == "v" for e in ok_entries)):
                pos_ok = sorted({e["pos"] or "phrase" for e in ok_entries})
                pos_bad = sorted({e["pos"] or "phrase" for e in notok_entries} | ({"v (-ing form)"} if ing_verb else set()))
                ents = [summarize_entry(e) for e in ok_entries + notok_entries]
                return {"status": "approved, but only as " + "/".join(pos_ok), "severity": "check",
                        "rule": "1.2" + (", 3.5" if ing_verb else ""), "type": "part-of-speech",
                        "message": f"“{text}” is approved only as {'/'.join(pos_ok)}, not as {'/'.join(pos_bad)}. Confirm the part of speech here. " + " | ".join(ents),
                        "entries": ents}
            restricted = [e for e in ok_entries if any(re.search(r"use\s*:\s*$", h) for h in e["help"])]
            if restricted:
                ents = [summarize_entry(e) for e in restricted]
                return {"status": "approved (restricted meaning)", "severity": "check", "rule": "1.3",
                        "type": "restricted-meaning",
                        "message": f"“{text}” is approved only with its approved meaning. Confirm the meaning here. " + " | ".join(ents),
                        "entries": ents}
            jargon = [e for e in ok_entries if e["headword"].lower() in SOFTWARE_SENSES]
            if jargon:
                ents = [summarize_entry(e) for e in jargon]
                sense = SOFTWARE_SENSES[jargon[0]["headword"].lower()]
                return {"status": "approved (restricted meaning)", "severity": "check", "rule": "1.3",
                        "type": "restricted-meaning",
                        "message": f"“{text}” is approved only with its approved meaning. Software text often uses it to mean “{sense}”: that meaning is not approved. Confirm the meaning here. " + " | ".join(ents),
                        "entries": ents}
            return {"status": "approved"}
        if unlisted:
            e, how = unlisted[0]
            if how == "ing":
                sev = "check" if heading else "error"
                return {"status": "-ing form", "severity": sev, "rule": "3.5", "type": "ing-form",
                        "message": f"“{text}” is the -ing form of the approved verb {e['headword']}. Rule 3.5 permits an -ing form only as a technical noun or a modifier in a technical noun"
                                   + (" (a heading can use one as a technical noun)." if heading else ". If it is one, claim it in the term list."),
                        "entries": [summarize_entry(e)]}
            if not e["forms"] and e["pos"] == "v":
                return {"status": "form not printed", "severity": "check", "rule": "1.4, 3.1",
                        "type": "unlisted-form",
                        "message": f"“{text}” is a form of the approved verb {e['headword']}, but the dictionary prints no forms for it (its STE example: {e['approved_example']}). Confirm the form.",
                        "entries": [summarize_entry(e)]}
            listed = ", ".join(e["forms"]) or "none (use MORE/MOST)"
            return {"status": "form not listed", "severity": "error", "rule": "1.4, 3.1", "type": "unlisted-form",
                    "message": f"“{text}” is a form of the approved {e['pos']} {e['headword']} that the dictionary does not list. Listed forms: {listed}.",
                    "entries": [summarize_entry(e)]}
        if notok_entries:
            ents = [summarize_entry(e) for e in notok_entries]
            via = sorted({how for e, how in notok if how not in ("head", "form")})
            base_note = ""
            if via and not any(how in ("head", "form") for e, how in notok):
                base_note = f" (a form of “{notok_entries[0]['headword']}”)"
            tn_hint = self.tn_hint(low)
            rule = "1.1" + (", 3.5" if ing_verb else "")
            msg = f"“{text}”{base_note} is not approved. " + " | ".join(ents)
            if ing_verb:
                msg += " | Rule 3.5: an -ing form is permitted only as a technical noun or a modifier in a technical noun."
            if cap_mid or all_caps:
                return {"status": "probable proper noun", "severity": "check", "rule": "1.5",
                        "type": "probable-proper-noun",
                        "message": f"“{text}” has a capital letter inside the sentence: probably a proper noun (rule 1.5 category 11 or 19). If it is, claim it in the term list. If it is the common word: {msg}",
                        "entries": ents}
            # The word can be a noun that the dictionary does not list: every not-approved entry
            # is a verb (or the match is only a plural, a comparative, or an -er noun), or the
            # dictionary gives the word itself as a technical noun alternative (SUPPORT (TN)).
            hows = {how for e, how in notok}
            pos_bad = {e["pos"] for e in notok_entries}
            self_tn = any((a.get("text") or "").upper().startswith(low.upper() + " (TN)") for e in notok_entries for a in e["alternatives"])
            # a word after an article, a possessive, or a preposition is used as a noun
            prev = getattr(t, "prev_low", "")
            noun_slot = prev in (DETERMINER_LIKE | {"of", "in", "on", "with", "for", "from", "into", "my"}) - {"only", "first", "last", "next", "same"}
            maybe_noun = (not ing_verb) and low not in MODALS and (
                self_tn or (pos_bad <= {"v"} and hows <= {"head", "s"} and noun_slot) or hows <= {"er", "est"})
            if maybe_noun:
                why = ("the dictionary gives it as a technical noun (TN) alternative" if self_tn
                       else "as a noun it is not in the dictionary")
                return {"status": "not approved as " + "/".join(sorted(p or "phrase" for p in pos_bad)),
                        "severity": "check", "rule": "1.1, 1.2, 1.5, 1.6", "type": "not-approved-other-pos",
                        "message": msg + f" | If “{text}” is a noun here, {why}: use it only as a technical noun (rule 1.5/1.6) and claim it in the term list. As a {'/'.join(sorted(p or 'phrase' for p in pos_bad))} it is not approved." + (f" The standard lists it as an example {tn_hint}." if tn_hint else ""),
                        "entries": ents}
            if tn_hint:
                return {"status": "not approved (possible technical name)", "severity": "check",
                        "rule": "1.1, 1.6, 1.12", "type": "not-approved-tn-example",
                        "message": msg + f" | The standard lists “{low}” as an example {tn_hint}: you can use it only as that technical name (rule 1.6 / 1.12); then claim it in the term list.",
                        "entries": ents}
            return {"status": "not approved", "severity": "error" if not heading else "error", "rule": rule,
                    "type": "not-approved", "message": msg, "entries": ents}
        # not in the dictionary
        if low in SPELLED_NUMBERS:
            return {"status": "claimed", "category": "number, rule 1.5 category 9", "source": "auto", "auto": True}
        if t.kind == "word" and low in UNITS and (t.unit or re.fullmatch(r"[\d.,]+", t.prev_low or "") or t.prev_low in SPELLED_NUMBERS):
            return {"status": "claimed", "category": "unit of measurement, rule 1.5 category 9", "source": "auto", "auto": True}
        hints = []
        ph = [e for k, es in self.lex.phrases.items() if k[0] == low or (len(k) > 1 and k[-1] == low and len(k) == 2) for e in es]
        if ph:
            hints.append("related dictionary entries: " + " | ".join(summarize_entry(e) for e in dedupe(ph)[:3]))
        tn_hint = self.tn_hint(low)
        if tn_hint:
            hints.append(f"the standard lists “{low}” as an example {tn_hint}")
        brit = self.british(low)
        if brit:
            return {"status": "British spelling", "severity": "error", "rule": "1.14", "type": "spelling",
                    "message": f"“{text}” is British spelling. Use the American spelling “{brit}” (rule 1.14), then check that word."}
        if low.endswith("ly") and len(low) > 4:
            base = low[:-2]
            for b in (base, base + "e", base[:-1] + "y" if base.endswith("i") else None):
                if b and any(e["approved"] and e["pos"] == "adj" for e in lex.by_key.get(b, [])):
                    hints.append(f"the adjective {b.upper()} is approved, but this adverb is not in the dictionary")
                    break
        if low.startswith("re") and len(low) > 4 and lex.by_key.get(low[2:].lstrip("-")):
            hints.append("the dictionary has an entry for re- (prefix): put AGAIN (adv) or BACK (adv) after the word without re-")
        if low.startswith(("un", "in", "im", "non", "dis")):
            for pre in ("non", "dis", "un", "in", "im"):
                if low.startswith(pre) and any(e["approved"] for e in lex.by_key.get(low[len(pre):].lstrip("-"), [])):
                    hints.append(f"NOT + {low[len(pre):].lstrip('-').upper()} can be an approved alternative")
                    break
        ing = low.endswith("ing") and len(low) > 5
        hint_s = (" Hint: " + "; ".join(hints) + ".") if hints else ""
        if (cap_mid or all_caps) and not heading:
            return {"status": "probable proper noun", "severity": "check", "rule": "1.5",
                    "type": "probable-proper-noun",
                    "message": f"“{text}” is not in the dictionary and has a capital letter inside the sentence: probably a proper noun or an abbreviation (rule 1.5 category 11 or 19, rule 8.6). Confirm it and claim it in the term list.{hint_s}"}
        return {"status": "not in dictionary", "severity": "check",
                "rule": "1.1, 1.5, 1.12" + (", 3.5" if ing else ""), "type": "not-in-dictionary",
                "message": f"“{text}” is not in the dictionary. It must be a technical noun (rule 1.5) or technical verb (rule 1.12) that you claim in the term list, or you must replace it."
                           + (" If it is an -ing verb form, rule 3.5 does not permit it." if ing else "") + hint_s}

    def tn_hint(self, low):
        out = []
        for key in {low, low[:-1] if low.endswith("s") else low, low[:-2] if low.endswith("es") else low}:
            out += [f"technical noun ({c})" for c in self.lex.tn_examples.get(key, [])]
            out += [f"technical verb ({c})" for c in self.lex.tv_examples.get(key, [])]
        return "; ".join(sorted(set(out)))

    def british(self, low):
        if low in BRITISH_WORDS:
            for pat, rep in BRITISH:
                cand = re.sub(pat, rep, low)
                if cand != low:
                    return cand
            return {"grey": "gray", "programme": "program", "artefact": "artifact",
                    "judgement": "judgment", "aluminium": "aluminum", "tyre": "tire"}.get(low, low)
        for pat, rep in BRITISH:
            if re.search(pat, low):
                cand = re.sub(pat, rep, low)
                if cand != low and (self.lex.by_key.get(cand) or self.lex.forms.get(cand)):
                    return cand
        return None

    def emit_word(self, t, r, label=None):
        word = label or t.text
        self.add(t.line, r["severity"], r["rule"], r["type"], r["message"], word=t.text,
                 entries=r.get("entries"))
        self.word_results.append((r["status"], t.text, t.line, r.get("entries") or []))

    # -- sentences ---------------------------------------------------------------------------------
    def lint_sentence(self, sent, b, depth, parent=None):
        groups = paren_groups(sent, depth)
        # parenthesis text: one word in this sentence, and its own sentence(s) (rule 8.5)
        inner_sents = []
        for a, z in groups:
            inner = sent[a + 1:z]
            if any(x.kind != "punct" for x in inner):
                inner_sents += split_sentences(inner, depth + 1)
        top = []
        k = 0
        gi = 0
        while k < len(sent):
            if gi < len(groups) and k == groups[gi][0]:
                a, z = groups[gi]
                if any(x.kind != "punct" for x in sent[a + 1:z]):
                    top.append(("paren", sent[a:z + 1]))
                k = z + 1
                gi += 1
                continue
            top.append(("tok", sent[k]))
            k += 1
        info = self.count_words(top)
        self.sentence_info(sent, b, kind="parenthesis" if depth else b.kind, info=info)
        self.check_length(sent, b, info, depth)
        self.verb_checks(sent, depth)
        self.multiword_nouns(sent, depth)
        for s in inner_sents:
            self.lint_sentence(s, b, depth + 1, parent=sent)

    def count_words(self, top):
        """Rule 8: count words. Returns strict and lenient counts and the units."""
        units = []
        i = 0
        items = top
        while i < len(items):
            kind, x = items[i]
            if kind == "paren":
                units.append(("(" + " ".join(t.text for t in x[1:-1] if t.kind != "punct") + ")", "parenthesis"))
                i += 1
                continue
            t = x
            if t.kind == "punct":
                i += 1
                continue
            if t.quoted:
                q = t.quoted
                span = [t]
                while i + 1 < len(items) and items[i + 1][0] == "tok" and items[i + 1][1].quoted == q:
                    i += 1
                    span.append(items[i][1])
                units.append(("“" + " ".join(s.text for s in span if s.kind != "punct") + "”", "quoted"))
                i += 1
                continue
            nxt = None
            if i + 1 < len(items) and items[i + 1][0] == "tok" and items[i + 1][1].kind != "punct":
                nxt = items[i + 1][1]
            if t.kind in ("num",) or t.low in SPELLED_NUMBERS:
                if nxt is not None and nxt.low in UNITS:
                    nxt.unit = True
                    units.append((f"{t.text} {nxt.text}", "number+unit"))
                    i += 2
                    continue
            if (t.low == "no." or (t.kind == "word" and t.text.isupper() and len(t.text) >= 2)) and nxt is not None and nxt.kind in ("num", "ref"):
                units.append((f"{t.text} {nxt.text}", "identifier"))
                i += 2
                continue
            units.append((t.text, t.kind))
            i += 1
        strict = len(units)
        # lenient: a run of capitalized words that are probable proper nouns, or a run of
        # upper-case words, counts as one word (rule 8.6 items 5 and 7)
        lenient = strict
        run = 0
        merged = []
        for (txt, kind), src in zip(units, range(len(units))):
            pass
        toks_seq = [x for k, x in items if k == "tok" and x.kind != "punct"]
        prev_proper = False
        for t in toks_seq:
            proper = (t.res or {}).get("status") == "probable proper noun" or (
                (t.res or {}).get("status") == "claimed" and t.text[:1].isupper() and not t.sstart
                and (t.res or {}).get("source") in ("allow-list",) and "11" in (t.res or {}).get("category", ""))
            if proper and prev_proper:
                lenient -= 1
            prev_proper = proper
        return {"strict": strict, "lenient": lenient, "units": [u for u, k in units]}

    def sentence_info(self, sent, b, kind, info=None):
        words = [t for t in sent if t.kind != "punct"]
        if not words:
            return
        text = " ".join(t.text for t in sent)
        text = re.sub(r"\s+([.,;:!?)\]”’])", r"\1", text)
        text = re.sub(r"([(\[“‘])\s+", r"\1", text)
        rec = {"line": sent[0].line, "end_line": sent[-1].line, "kind": kind, "text": text}
        if info:
            rec.update(words=info["strict"], words_lenient=info["lenient"], units=info["units"])
        self.sentences.append(rec)

    def imperative(self, sent):
        words = [t for t in sent if t.kind != "punct"]
        if len(words) < 2:
            return False
        w0, w1 = words[0], words[1]
        if w0.low in ("note", "notes") and len(words) > 2:
            w0, w1 = words[1], words[2]
        if w0.low in ("do", "don't") and w1.low == "not":
            return True
        if w0.low == "never":
            return True
        if w0.kind != "word" or not w0.text[:1].isupper():
            return False
        # a claimed technical noun is not a verb (rule 1.7): "Build servers get updates", "Fly
        # renamed its plan". A claimed technical verb can still start an instruction.
        r0 = w0.res or {}
        if r0.get("status") == "claimed" and not str(r0.get("category", "")).startswith("TV"):
            return False
        if w1.low in BE_FORMS | HAVE_FORMS | MODALS | {"does", "do", "did"}:
            return False
        if w0.low == "make" and w1.low == "sure":
            return True
        base = w0.low
        is_verb = base in self.lex.verb_bases or base in self.lex.tv_examples
        if not is_verb:
            return False
        # a word that is also a noun or adjective is an imperative only if the next word is
        # not a verb form (Test B is ...)
        if self.lex.pos_set(base) - {"v"} and self.lex.is_verb_form(w1.low):
            return False
        return True

    def check_length(self, sent, b, info, depth):
        strict, lenient = info["strict"], info["lenient"]
        line, end = sent[0].line, sent[-1].line
        is_imp = self.imperative(sent)
        snippet = " ".join(t.text for t in sent if t.kind != "punct")
        snippet = "“" + (snippet[:60] + " …" if len(snippet) > 60 else snippet) + "” "
        where = {"item": "Vertical-list item (counts as a sentence, rule 8.4)",
                 "cell": "Table cell sentence", "para": "Sentence",
                 "heading": "Heading"}.get(b.kind, "Sentence")
        if depth:
            where = "Text in parentheses (its own sentence, rule 8.5)"
        if strict > LIMIT_DESCRIPTIVE:
            if lenient > LIMIT_DESCRIPTIVE:
                self.add(line, "error", "6.3", "sentence-length",
                         f"{snippet}{where} has {strict} words (maximum {LIMIT_DESCRIPTIVE} for descriptive writing)."
                         + (f" Even if the capitalized names count as one word each (rule 8.6), it has {lenient}." if lenient != strict else ""),
                         end_line=end, words=strict)
            else:
                self.add(line, "check", "6.3, 8.6", "sentence-length",
                         f"{snippet}{where} has {strict} words, or {lenient} if each run of capitalized proper-noun words counts as one word (rule 8.6). Confirm that each run is a proper noun of the kind that rule 8.6 item 7 names.",
                         end_line=end, words=strict)
        if is_imp:
            msg = snippet + "This sentence starts with a verb: it is probably an instruction (imperative). Descriptive writing must not use the imperative (rule 4.1, section 6). If this text is a procedure, use procedural rules (section 5)."
            if strict > LIMIT_PROCEDURAL:
                msg += f" As a procedure sentence it has {strict} words; the procedural maximum is {LIMIT_PROCEDURAL} (rule 5.1)."
            self.add(line, "check", "4.1, 5.1, 5.3", "imperative", msg, end_line=end, words=strict)

    def verb_checks(self, sent, depth):
        lex = self.lex
        words = [t for t in sent if t.kind != "punct" and t.depth == depth and not t.quoted]
        n = len(words)

        def participle(w):
            lo = w.low
            if w.kind != "word":
                return False
            if lo in lex.participles or lo in IRREGULAR_PARTICIPLES:
                return True
            if lo.endswith("ed") and len(lo) > 4 and lo not in ED_NOT_PARTICIPLE:
                return True
            return False

        def approved_adj(lo):
            return any(e["approved"] and e["pos"] == "adj" for e in lex.by_key.get(lo, []))

        def skip_adv(j):
            k = 0
            while j < n and k < 3 and (words[j].low in SKIP_ADVERBS or (words[j].low.endswith("ly") and words[j].low not in ("only", "early", "apply", "supply", "reply", "fly"))):
                j += 1
                k += 1
            return j

        for i, w in enumerate(words):
            lo = w.low
            # rule 1.3: BY (prep) has only the meaning "mathematical function word" (p. 182);
            # all its STE examples are arithmetic (divide by, increase by 10 degrees).
            if lo == "by" and (w.res or {}).get("status") == "approved":
                nxt = words[i + 1] if i + 1 < n else None
                numeric = nxt is not None and (nxt.kind in ("num", "numword") or nxt.low in SPELLED_NUMBERS
                                               or nxt.low in ("more", "less", "approximately", "almost"))
                math_verb = any(x.low in MATH_VERB_FORMS for x in words[:i])
                if not (numeric or math_verb):
                    self.add(w.line, "check", "1.3", "restricted-meaning",
                             "“by”: BY (prep) is approved only as a mathematical function word (p. 182; divide by two, increase by 10 degrees). For an agent, a means, or a method, use a different construction (active voice, WITH, FROM, IF).",
                             word="by")
            if lo in HAVE_FORMS:
                j = skip_adv(i + 1)
                if j < n and participle(words[j]) and not (lo == "having") and not approved_adj(words[j].low):
                    if lo == "had" and words[j].low == "better":
                        continue
                    self.add(w.line, "error", "3.2, 3.4", "perfect-tense",
                             f"“{w.text} … {words[j].text}”: a perfect tense (have/has/had + past participle). Use the simple past or simple present tense.",
                             word=f"{w.text} {words[j].text}")
                elif lo == "having":
                    pass
            if lo in BE_FORMS:
                j = skip_adv(i + 1)
                if j >= n:
                    continue
                nx = words[j]
                # progressive: be + -ing
                if nx.kind == "word" and nx.low.endswith("ing") and len(nx.low) > 4 and not approved_adj(nx.low) and nx.low not in ("during", "something", "nothing", "anything", "everything"):
                    self.add(w.line, "error", "3.2", "progressive",
                             f"“{w.text} … {nx.text}”: a progressive tense (be + -ing). Use the simple present or simple past tense.",
                             word=f"{w.text} {nx.text}")
                    continue
                if not participle(nx):
                    continue
                prev = [x.low for x in words[max(0, i - 3):i]]
                modal = [p for p in prev if p in MODALS]
                to_be = lo == "be" and i >= 2 and words[i - 1].low == "to" and words[i - 2].low in BE_FORMS
                phrase = f"{' '.join(x.text for x in words[i - (len(prev) if modal else 0):i] if modal) + ' ' if modal else ''}{w.text} {nx.text}".strip()
                after = [x.low for x in words[j + 1:j + 6]]
                if (modal and lo == "be") or to_be:
                    if approved_adj(nx.low):
                        self.add(w.line, "check", "3.3, 3.4", "modal-passive",
                                 f"“{phrase}”: a modal or “to be” with “be” and a past participle. If “{nx.text}” is the approved adjective (a condition), this can be correct (rule 3.3); if it is an action, it is a complex verb construction (rule 3.4). Rewrite in the active voice.",
                                 word=phrase)
                    else:
                        self.add(w.line, "error", "3.4, 3.6", "modal-passive",
                                 f"“{phrase}”: a complex verb construction in the passive voice (rule 3.4 gives “can be adjusted”, “must be adjusted”, “will be adjusted” as non-STE). Use the active voice.",
                                 word=phrase)
                    continue
                if approved_adj(nx.low) and "by" not in after:
                    continue   # rule 3.3: an approved adjective after "be" shows a condition
                if "by" in after:
                    self.add(w.line, "check", "3.6", "passive-agent",
                             f"“{w.text} {nx.text} … by”: passive voice with an agent. Rule 3.6 does not permit the passive when the text gives the agent, and this text seems to give it. Use the active voice (make the agent the subject).",
                             word=f"{w.text} {nx.text}")
                else:
                    self.add(w.line, "check", "3.3, 3.6", "passive",
                             f"“{w.text} {nx.text}”: passive voice, or a past participle used as an adjective. Correct only if it shows a condition (rule 3.3) or, in descriptive writing, if the agent is unknown (rule 3.6). Otherwise use the active voice.",
                             word=f"{w.text} {nx.text}")
            if lo in ("get", "gets", "got", "gotten", "getting"):
                if i + 1 < n and participle(words[i + 1]):
                    self.add(w.line, "check", "3.6, 9.2", "passive",
                             f"“{w.text} {words[i + 1].text}”: a passive with “get”. GET (v) must not mean BECOME; use the active voice.",
                             word=f"{w.text} {words[i + 1].text}")
            # GR-1: make sure that
            if lo in ("make", "makes", "made") and i + 1 < n and words[i + 1].low == "sure":
                if i + 2 >= n or words[i + 2].low != "that":
                    self.add(w.line, "check", "GR-1", "conjunction-that",
                             "“make sure” without “that”: GR-1 recommends “make sure that”.",
                             word=f"{w.text} sure")
            # rule 9.3: phrasal verbs
            if i + 1 < n and words[i + 1].low in PARTICLES and w.kind == "word" and (w.res or {}).get("status") not in ("not approved", "claimed"):
                nxt2 = words[i + 2].low if i + 2 < n else ""
                if lex.is_verb_form(lo) and nxt2 not in ("of", "from", "to") and not (words[i + 1].res or {}).get("phrase"):
                    pos = lex.pos_set(lo)
                    if "v" in pos or lo in lex.forms:
                        self.add(w.line, "check", "9.3", "phrasal-verb",
                                 f"“{w.text} {words[i + 1].text}”: possibly a phrasal verb. Rule 9.3 does not permit verb + particle combinations that are not in the dictionary. Use one approved verb.",
                                 word=f"{w.text} {words[i + 1].text}")

    def multiword_nouns(self, sent, depth):
        lex = self.lex
        run = []

        def nominal(t):
            if t.kind == "punct" or t.depth != depth:
                return False
            if t.kind in ("code", "id", "path", "abbr"):
                return True
            if t.kind in ("num", "ref", "date", "url", "symbol"):
                return False
            if t.quoted:
                return False
            lo = t.low.replace("’", "'")
            if lo.endswith("'s") or lo.endswith("'"):
                return False
            if lo in DETERMINER_LIKE or lo in SPELLED_NUMBERS or lo in BE_FORMS | HAVE_FORMS | MODALS:
                return False
            res = t.res or {}
            if res.get("status") in ("claimed", "probable proper noun", "not in dictionary"):
                return True
            if res.get("phrase"):
                return False
            pos = lex.pos_set(lo.split("-")[-1]) if "-" in lo else lex.pos_set(lo)
            if not pos:
                return True
            if pos & {"n", "adj", "TN"}:
                if lo.endswith("ed") and "v" in pos and "adj" not in pos and "n" not in pos:
                    return False
                return True
            return False

        def flush():
            if len(run) > MAX_MULTIWORD:
                # count a run of claimed multi-word terms (glossary, term list) as written
                text = " ".join(t.text for t in run)
                self.add(run[0].line, "check", "2.1", "multi-word-noun",
                         f"Possible multi-word noun of {len(run)} words: “{text}” (maximum {MAX_MULTIWORD}, rule 2.1). If it is one, use prepositions or a shorter form (rule 2.2).",
                         word=text)
            run.clear()

        for t in sent:
            if t.depth != depth:
                if t.kind != "punct":
                    flush()
                continue
            if nominal(t):
                run.append(t)
            else:
                flush()
        flush()

    # -- vertical lists (rule 4.3) ------------------------------------------------------------------
    def list_checks(self, prepared):
        lists = collections.OrderedDict()
        for idx, (b, ms, toks) in enumerate(prepared):
            if b.kind == "item":
                lists.setdefault(b.list_id, []).append((idx, b, toks))
        for lid, items in lists.items():
            first_idx = items[0][0]
            prev = None
            for k in range(first_idx - 1, -1, -1):
                pb = prepared[k][0]
                if pb.kind in ("para", "heading", "cell", "item"):
                    prev = prepared[k]
                    break
            if prev is not None and prev[0].kind == "para":
                ptxt = prev[1].s.rstrip()
                if not ptxt.endswith(":"):
                    self.add(items[0][1].line, "check", "4.3", "vertical-list",
                             "The text before this vertical list does not end with a colon. Rule 4.3: the sentence that introduces the list must end with a colon.")
            elif prev is None or prev[0].kind == "heading":
                self.add(items[0][1].line, "check", "4.3", "vertical-list",
                         "This vertical list has no introductory sentence that ends with a colon (rule 4.3). A reader must decide if it needs one.")
            for pos, (idx, b, toks) in enumerate(items):
                words = [t for t in toks if t.kind != "punct"]
                if not words:
                    continue
                first = words[0]
                if first.kind == "word" and first.text[:1].islower():
                    sev = "error" if (first.res or {}).get("status") not in ("not in dictionary", "claimed") else "check"
                    self.add(b.line, sev, "4.3", "vertical-list",
                             f"List item starts with a lowercase letter (“{first.text}”). Rule 4.3: start each item with an uppercase letter.")
                last_tok = toks[-1]
                if last_tok.kind == "punct" and last_tok.text in (",", ";"):
                    self.add(last_tok.line, "error", "4.3", "vertical-list",
                             f"List item ends with “{last_tok.text}”. Rule 4.3: a list item must not end with a comma or a semicolon.")
                if pos == len(items) - 1 and not (last_tok.kind == "punct" and last_tok.text in (".", "!", "?")):
                    self.add(last_tok.line, "error", "4.3", "vertical-list",
                             "The last item of a vertical list must end with a period (rule 4.3).")

    # -- report ---------------------------------------------------------------------------------
    def report(self, path):
        if self.levels:
            self.findings = apply_levels(self.findings, self.levels)
        f = sorted(self.findings, key=lambda x: (x["line"], SEV_RANK[x["severity"]], x["rule"]))
        # remove exact duplicates
        seen, uniq = set(), []
        for x in f:
            k = (x["line"], x["type"], x["message"])
            if k not in seen:
                seen.add(k)
                uniq.append(x)
        longest = max((s for s in self.sentences if "words" in s), key=lambda s: s["words"], default=None)
        rep = {"file": str(path)}
        rep.update(summarize_findings(uniq))
        rep.update(sentences=self.sentences, longest_sentence=longest,
                   claimed=list(self.claimed.values()))
        order = ("file", "errors", "checks", "counts", "findings", "sentences", "longest_sentence",
                 "not_in_dictionary", "not_approved", "claimed")
        return {k: rep[k] for k in order}


def summarize_findings(findings):
    """The parts of a report that come from its findings."""
    counts = collections.Counter(x["type"] for x in findings)
    sev = collections.Counter(x["severity"] for x in findings)
    not_in = collections.OrderedDict()
    not_ok = collections.OrderedDict()
    for x in findings:
        if x["type"] in ("not-in-dictionary", "probable-proper-noun"):
            w = x.get("word", "")
            not_in.setdefault(w, {"word": w, "type": x["type"], "lines": []})["lines"].append(x["line"])
        if x["type"] in ("not-approved", "not-approved-tn-example", "not-approved-other-pos"):
            w = x.get("word", "")
            d = not_ok.setdefault(w.lower(), {"word": w, "lines": [], "entries": x.get("entries") or []})
            d["lines"].append(x["line"])
    return {"errors": sev.get("error", 0), "checks": sev.get("check", 0),
            "counts": dict(sorted(counts.items())), "findings": findings,
            "not_in_dictionary": list(not_in.values()), "not_approved": list(not_ok.values())}


def error_key(f):
    """Which errors are "the same" when a change is compared with the old text (the hook
    uses the same key): a word error by its word, a phrase or sentence error only by its type."""
    word = (f.get("word") or "").lower()
    return (f["rule"], f["type"], word if f["type"] == "not-approved" or " " not in word else "")


def compare_with_base(rep, text, base_rep, base_text):
    """Keep only the errors that the new text adds; checks stay. An error is kept (not added) when
    an old error has the same key and the same source line text; then, for the errors that are
    left, when an old error that is left has the same key (the most similar line first)."""
    import difflib
    new_lines, old_lines = text.split("\n"), base_text.split("\n")

    def src(f, lines):
        n = f.get("line", 0)
        return lines[n - 1].strip() if 0 < n <= len(lines) else ""

    errs = [f for f in rep["findings"] if f["severity"] == "error"]
    old = [(error_key(f), src(f, old_lines)) for f in base_rep["findings"] if f["severity"] == "error"]
    kept = set()
    for i, f in enumerate(errs):
        pair = (error_key(f), src(f, new_lines))
        if pair in old:
            old.remove(pair)
            kept.add(i)
    pairs = []
    for i, f in enumerate(errs):
        if i in kept:
            continue
        k, s = error_key(f), src(f, new_lines)
        for j, (ok, os_) in enumerate(old):
            if ok == k:
                pairs.append((-difflib.SequenceMatcher(None, s, os_).ratio(), i, j))
    used = set()
    for _, i, j in sorted(pairs):
        if i not in kept and j not in used:
            kept.add(i)
            used.add(j)
    added = [f for i, f in enumerate(errs) if i not in kept]
    findings = [f for f in rep["findings"] if f["severity"] != "error" or any(f is a for a in added)]
    out = dict(rep)
    out.update(summarize_findings(findings))
    out.update(base=base_rep["file"], added=len(added), kept=len(errs) - len(added))
    return out


# --------------------------------------------------------------------------------------------
# Rule levels
# --------------------------------------------------------------------------------------------

LEVELS = ("error", "check", "off")
# A KEY is a type of finding or a rule number. rule_keys.py has the list of the types and the check
# of a KEY. The hook checks the keys of the config, and it does not import this file.
from rule_keys import is_known_key, key_problem  # noqa: E402
# The types of error that a word choice causes: the cause is the dictionary. The preset "lite"
# makes them checks. Each other type of error is about structure or grammar, and stays an error
# in each preset: sentence-length, paragraph-length, perfect-tense, progressive, modal-passive,
# contraction, semicolon, vertical-list. (A hyphenated word or a word with a slash gives the type
# of its worst part.)
WORD_ERROR_TYPES = ("not-approved", "ing-form", "unlisted-form", "spelling", "gender-word")
PRESETS = {
    "standard": {},
    "lite": {t: "check" for t in WORD_ERROR_TYPES},
    # Each word that is not in the dictionary must be in the term list.
    "strict": {"not-in-dictionary": "error", "probable-proper-noun": "error"},
}


def parse_rule(spec):
    """Read one --rule KEY=LEVEL. Return (KEY, LEVEL), or None when the text is not correct."""
    key, eq, level = spec.rpartition("=")
    if not eq or not key or level not in LEVELS:
        return None
    return key, level


def make_levels(preset="standard", rules=()):
    """The levels as a list of (KEY, LEVEL). The preset comes first, then each --rule in its order.
    The last KEY that applies to a finding gives its level."""
    return sorted(PRESETS[preset].items()) + list(rules)


def apply_levels(findings, levels):
    """Give each finding its final severity, and remove each finding at the level "off". KEY applies
    to a finding when it is the type of the finding or one of its rule numbers."""
    out = []
    for f in findings:
        keys = {f["type"]} | set(f["rule"].split(", "))
        level = f["severity"]
        for key, lv in levels:
            if key in keys:
                level = lv
        if level != "off":
            f["severity"] = level
            out.append(f)
    return out


SEV_ORDER = {None: 0, "check": 1, "error": 2}
SEV_RANK = {"error": 0, "check": 1}


def dedupe(seq):
    out = []
    for x in seq:
        if not any(x is y for y in out):
            out.append(x)
    return out


# --------------------------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------------------------

def print_human(rep, out=sys.stdout, brief=False):
    w = out.write
    w(f"\n=== {rep['file']}\n")
    by_line = collections.OrderedDict()
    for x in rep["findings"]:
        by_line.setdefault(x["line"], []).append(x)
    for line, xs in by_line.items():
        w(f"\nline {line}:\n")
        for x in xs:
            rng = f" (to line {x['end_line']})" if x.get("end_line") else ""
            w(f"  [{x['severity']}] rule {x['rule']} {x['type']}{rng}: {x['message']}\n")
    if brief:
        return
    w("\n--- Summary\n")
    w(f"errors: {rep['errors']}   checks: {rep['checks']}\n")
    w("finding type                     count\n")
    for k, v in rep["counts"].items():
        w(f"  {k:<30} {v}\n")
    s = rep["longest_sentence"]
    if s:
        w(f"longest sentence: {s['words']} words (lenient {s['words_lenient']}), line {s['line']}: {s['text'][:160]}\n")
    paras = [x for x in rep["sentences"] if x.get("words") is not None]
    if paras:
        over = [x for x in paras if x["words"] > LIMIT_DESCRIPTIVE]
        w(f"sentences: {len(paras)} checked, {len(over)} over {LIMIT_DESCRIPTIVE} words\n")
    if rep["not_in_dictionary"]:
        w("\nwords not in the dictionary (technical name, technical verb, or replace):\n")
        for x in rep["not_in_dictionary"]:
            tag = " (probable proper noun)" if x["type"] == "probable-proper-noun" else ""
            w(f"  {x['word']}{tag}  lines {', '.join(map(str, x['lines']))}\n")
    if rep["not_approved"]:
        w("\nnot-approved words and their alternatives:\n")
        for x in rep["not_approved"]:
            w(f"  {x['word']}  lines {', '.join(map(str, x['lines']))}\n")
            for e in x["entries"]:
                w(f"      {e}\n")
    if rep["claimed"]:
        w("\nclaimed technical names and verbs (audit these claims):\n")
        for c in sorted(rep["claimed"], key=lambda c: (c["source"], c["category"], c["term"].lower())):
            source = "term list" if c["source"] == "allow-list" else c["source"]
            w(f"  [{source}] {c['term']}  — {c['category']}  x{c['count']} (lines {', '.join(map(str, c['lines']))})\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check Markdown against ASD-STE100 Issue 9.")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--terms", "--allow", dest="allow", action="append", default=[], metavar="TERMS.tsv",
                    help="term list of technical names: term<TAB>category[<TAB>note]")
    ap.add_argument("--glossary", action="append", default=[], metavar="GLOSSARY.md",
                    help="Markdown file whose bold terms are technical names")
    ap.add_argument("--glossary-exclude", action="append", default=[], metavar="TEXT",
                    help="a bold text of a glossary file that is not a technical name")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--dictionary", default=str(DICT_PATH))
    ap.add_argument("--brief", action="store_true",
                    help="print only the findings under their line numbers, and the TOTAL line")
    ap.add_argument("--base", metavar="OLD.md",
                    help="report only the errors that FILE adds compared with OLD.md (one FILE only)")
    ap.add_argument("--level", choices=sorted(PRESETS), default="standard",
                    help="preset of severities (default: standard)")
    ap.add_argument("--rule", action="append", default=[], metavar="KEY=LEVEL",
                    help="set the level (error, check, off) of a finding type or a rule number")
    args = ap.parse_args(argv)
    if args.base and len(args.files) != 1:
        print("--base takes exactly one FILE", file=sys.stderr)
        return 2
    rules = [parse_rule(r) for r in args.rule]
    for spec, rule in zip(args.rule, rules):
        if rule is None:
            print(f"--rule {spec}: give KEY=LEVEL, and LEVEL must be one of: {', '.join(LEVELS)}",
                  file=sys.stderr)
            return 2
        if not is_known_key(rule[0]):
            print(f"--rule {spec}: {key_problem(rule[0])}", file=sys.stderr)
            return 2
    try:
        data = json.loads(pathlib.Path(args.dictionary).read_text())
    except FileNotFoundError:
        print(f"the dictionary is not there ({args.dictionary}). In Claude Code, type /sternly:setup to make it "
              "from your PDF of ASD-STE100 Issue 9. In a terminal: sternly build-dictionary <PDF>", file=sys.stderr)
        return 2
    lex = Lexicon(data)
    claims = Claims()
    for f in args.glossary + args.allow:
        if not pathlib.Path(f).is_file():
            print(f"{f}: not found", file=sys.stderr)
            return 2
    n_gloss = sum(load_glossary(claims, g, args.glossary_exclude) for g in args.glossary)
    n_allow = sum(load_allow(claims, a) for a in args.allow)
    linter = Linter(lex, claims, make_levels(args.level, rules))
    reports = []
    for f in args.files + ([args.base] if args.base else []):
        if not pathlib.Path(f).exists():
            print(f"{f}: not found", file=sys.stderr)
            return 2
    for f in args.files:
        reports.append(linter.lint_file(f))
    if args.base:
        base_rep = linter.lint_file(args.base)
        reports = [compare_with_base(reports[0], pathlib.Path(args.files[0]).read_text(),
                                     base_rep, pathlib.Path(args.base).read_text())]
    total_err = sum(r["errors"] for r in reports)
    if args.json:
        json.dump({"glossary_terms": n_gloss, "allow_list_terms": n_allow, "files": reports,
                   "errors": total_err, "checks": sum(r["checks"] for r in reports)},
                  sys.stdout, ensure_ascii=False, indent=1)
        sys.stdout.write("\n")
    else:
        for r in reports:
            print_human(r, brief=args.brief)
        added = f" added ({reports[0]['kept']} kept from the old file)" if args.base else ""
        print(f"\nTOTAL: {total_err} errors{added}, {sum(r['checks'] for r in reports)} checks in {len(reports)} file(s)")
    return 1 if total_err else 0


if __name__ == "__main__":
    sys.exit(main())
