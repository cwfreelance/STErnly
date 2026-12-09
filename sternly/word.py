"""word.py: tell if a word is approved in the dictionary, before you write it.

Usage: sternly word WORD [MORE ...]      (put a phrase in quotes: sternly word "make sure")
       sternly categories                (the categories of technical names, for a term list)

For each word it prints the result and the dictionary entries:
    approved        the word, or a form of it that the dictionary lists, is approved
    not approved    the dictionary gives the alternatives
    claimed         the term list or the glossary of the config of the repo has the word
    not in the dictionary   use it only as a technical name in the term list, or replace it
It finds the forms of a word as the linter does (Lexicon.candidates).
Exit code 0 when each word is approved or claimed, 1 when not, 2 when the dictionary or the config
cannot be read. The message of a missing dictionary starts with "sternly: the dictionary is not there"
(/sternly:setup looks for this text).
"""
import json
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import guard  # noqa: E402
import ste_lint as L  # noqa: E402


def claim_sources(rules):
    """(path, Claims) for each term list and glossary of the config."""
    out = []
    def glossary(c, path):
        L.load_glossary(c, path, rules.glossary_exclude)

    for path, load in [(p, L.load_allow) for p in rules.terms] + [(p, glossary) for p in rules.glossary]:
        if path.is_file():
            c = L.Claims()
            load(c, path)
            out.append((path, c))
    return out


def find_claim(sources, words, root):
    for path, c in sources:
        n, rec = c.match(words, 0, True)
        if n == len(words):
            try:
                path = path.relative_to(root)
            except ValueError:
                pass
            note = f" ({rec['note']})" if rec["note"] else ""
            return f"claimed in {path}: {rec['term']}, {rec['category']}{note}"
    return None


def phrase_entries(lex, words):
    """The dictionary entries of a phrase, also with an inflected first word ("makes sure")."""
    lows = tuple(w.lower() for w in words)
    ents = lex.phrases.get(lows, []) + lex.phrase_forms.get(lows, [])
    if ents:
        return ents
    for base, kind in L.deinflect(lows[0]) + [(L.IRREGULAR.get(lows[0], lows[0]), "irr")]:
        ents = [e for e in lex.phrases.get((base,) + lows[1:], []) if e["pos"] == "v"]
        if ents:
            return ents
    return []


NOT_IN = ("not in the dictionary. Use it only as a technical name in the term list "
          "(rule 1.5 or 1.12), or replace it")


def word_result(lex, word):
    """(ok, head, lines) for one word. The rules agree with Linter.lookup and Linter.word_status."""
    low = word.replace("’", "'").lower()
    if L.CONTRACTION_RE.search(low) or low in L.S_CONTRACTIONS or low in ("can't", "won't"):
        return False, "not approved: a contraction. Write all the words in full (rule 4.2)", []
    if low.endswith("'s"):
        low = low[:-2]
    elif low.endswith("'") and len(low) > 2:
        low = low[:-1]
    if low in L.GENDER_WORDS:
        return False, "not approved: a gender-specific word. Use a neutral word (rule GR-7)", []
    cands = lex.candidates(low)
    ok, notok, unlisted = [], [], []
    for e, how in cands:
        if not e["approved"]:
            notok.append((e, how))
        elif how in ("head", "form") or (how in ("s", "irr") and e["pos"] == "n"):
            ok.append((e, how))
        else:
            unlisted.append((e, how))
    ok_entries = L.dedupe([e for e, h in ok])
    notok_entries = L.dedupe([e for e, h in notok])
    if ok_entries:
        lines = [L.summarize_entry(e) for e in ok_entries]
        bases = sorted({e["headword"] for e, h in ok if h != "head"})
        head = "approved" + (f" (a form of {', '.join(bases)})" if bases and not any(h == "head" for e, h in ok) else "")
        if notok_entries:
            head += ". Other entries are not approved: use the word only with the approved part of speech and meaning"
            lines += [L.summarize_entry(e) for e in notok_entries]
        return True, head, lines
    if unlisted:
        e, how = unlisted[0]
        if how == "ing":
            head = (f"not approved: the -ing form of the approved verb {e['headword']}. Rule 3.5 permits it only "
                    "in a technical name")
        elif not e["forms"] and e["pos"] == "v":
            return True, (f"approved, but confirm the form: the dictionary prints no forms for the verb "
                          f"{e['headword']}"), [L.summarize_entry(e)]
        else:
            listed = ", ".join(e["forms"]) or "none"
            head = f"not approved: a form of {e['headword']} that the dictionary does not list (listed forms: {listed})"
        return False, head, [L.summarize_entry(e)]
    if notok_entries:
        return False, "not approved", [L.summarize_entry(e) for e in notok_entries]
    if low in L.SPELLED_NUMBERS:
        return True, "approved: a number (rule 1.5 category 9)", []
    american = L.Linter(lex, L.Claims()).british(low)
    if american:
        return False, f"not approved: British spelling. Use the American spelling “{american}” (rule 1.14)", []
    return False, NOT_IN, []


def print_categories(data):
    """The categories of technical names that the dictionary file has, for the category field of a
    term list."""
    cats = data.get("categories") or {}
    for key, name, rule, tag in (("technical_nouns", "Technical nouns", "1.5", "TN"),
                                 ("technical_verbs", "Technical verbs", "1.12", "TV")):
        print(f"{name}. In the term list: {tag} rule {rule} category <number>")
        for c in cats.get(key) or []:
            print(f"  {c['category']:<5} {c['title']}")


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0 if argv else 2
    categories = argv == ["--categories"]
    repo = guard.repo_at(os.getcwd())
    try:
        rules = guard.rules_of(repo, repo.here) if repo else None
    except guard.ConfigError as e:
        print(f"sternly: the config is not correct. {e}", file=sys.stderr)
        return 2
    dict_path = rules.dictionary if rules else L.DICT_PATH
    try:
        data = json.loads(pathlib.Path(dict_path).read_text())
        if categories:
            print_categories(data)
            return 0
        lex = L.Lexicon(data)
    except FileNotFoundError:
        print(f"sternly: the dictionary is not there ({dict_path}). In Claude Code, type /sternly:setup to make it "
              "from your PDF of ASD-STE100 Issue 9. In a terminal: sternly build-dictionary <PDF>", file=sys.stderr)
        return 2
    try:
        sources = claim_sources(rules) if rules else []
    except SystemExit as e:
        print(f"sternly: {e}", file=sys.stderr)
        return 2
    root = rules.root if rules else None
    all_ok = True
    for arg in argv:
        words = arg.split()
        if not words:
            continue
        claim = find_claim(sources, words, root)
        if claim:
            print(f"{arg}: {claim}")
            continue
        if len(words) > 1:
            ents = phrase_entries(lex, words)
            if ents:
                ok = any(e["approved"] for e in ents)
                all_ok = all_ok and ok
                print(f"{arg}: {'approved' if ok else 'not approved'}")
                for e in ents:
                    print(f"  {L.summarize_entry(e)}")
                continue
            print(f"{arg}: not a phrase of the dictionary. Each word:")
        for w in words:
            w = w.strip(".,;:!?()\"")
            if not w:
                continue
            claim = find_claim(sources, [w], root) if len(words) > 1 else None
            if claim:
                print(f"{w}: {claim}")
                continue
            ok, head, lines = word_result(lex, w)
            # As the linter does: a hyphenated word that is not in the dictionary is checked by its parts.
            if head == NOT_IN and "-" in w.strip("-"):
                if all(word_result(lex, s)[0] for s in w.split("-") if s):
                    ok, head = True, "approved (each part of the hyphenated word)"
            all_ok = all_ok and ok
            print(f"{w}: {head}")
            for line in lines:
                print(f"  {line}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
