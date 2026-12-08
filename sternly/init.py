"""init.py: set up STErnly in a git repo. Run it at the top level of the repo.

Usage: sternly init [--dry-run]

It writes .sternly.json when the repo has none, and the term list docs/ste-terms.tsv when it is not
there. It never writes over a file. The term list gets the candidates for technical names: the words
of the tracked Markdown files that the linter does not find in the dictionary. Each candidate is a
comment, so that a person must approve it. --dry-run prints what it would write and writes nothing.
Exit code 0 when it is done, 2 when the directory is not the top level of a git repo.
"""
import collections
import json
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ste_lint as L  # noqa: E402

CONFIG = ".sternly.json"
TERMS = "docs/ste-terms.tsv"
GLOSSARY = "GLOSSARY.md"
MAX_CANDIDATES = 60
SKIP_FOLDERS = {"node_modules", "examples", "tests"}

HEADER = """\
# The term list of STErnly: the technical names of this project.
# One line: term<TAB>category<TAB>note. The category starts with TN (technical noun) or TV (technical verb).
# A term in lower case agrees with each mix of capital letters. A term with a capital letter agrees only with that capital letter.
# The linter does not read a line that starts with "#".
#
# "sternly init" found the candidates below in the Markdown files of the repo. They are not approved.
# To approve a technical name, remove the "# " at the start of its line, and replace "?" with the category of the standard.
# Do not approve a word that is only a common word: replace it in the text.
"""


def git_lines(top, *args):
    p = subprocess.run(["git", "-C", str(top)] + list(args), capture_output=True, text=True)
    return p.stdout.splitlines() if p.returncode == 0 else None


def markdown_files(top):
    return [f for f in git_lines(top, "ls-files", "--", "*.md") or [] if (top / f).is_file()]


def config_for(top, md):
    folders = sorted({f.split("/")[0] for f in md if "/" in f}
                     - SKIP_FOLDERS, key=lambda d: (d != "docs", d))
    folders = [d for d in folders if not d.startswith(".")]
    cfg = {"terms": [TERMS]}
    if (top / GLOSSARY).is_file():
        cfg["glossary"] = [GLOSSARY]
    if folders:
        cfg["files"] = [{"paths": [f"{d}/**/*.md"], "mode": "report"} for d in folders]
    cfg["records"] = {"limits": {"pr-body": 300, "issue-body": 400, "comment": 120}}
    return cfg


def candidates(lex, top, md, glossaries, terms=()):
    """(word, uses, first place) for the words that the linter reports as not in the dictionary or
    as a probable proper noun. The most frequent first. A word that a glossary or a term list of
    the config has is not a candidate."""
    claims = L.Claims()
    for g in glossaries:
        if (top / g).is_file():
            L.load_glossary(claims, top / g)
    for t in terms:
        if (top / t).is_file():
            try:
                L.load_allow(claims, top / t)
            except SystemExit:      # a line that is not correct: the linter reports it
                pass
    linter = L.Linter(lex, claims)
    count, first, spelling = collections.Counter(), {}, collections.defaultdict(collections.Counter)
    for f in md:
        try:
            rep = linter.lint_file(top / f)
        except (OSError, UnicodeDecodeError):
            continue
        for x in rep["findings"]:
            if x["type"] in ("not-in-dictionary", "probable-proper-noun") and x.get("word"):
                key = x["word"].lower()
                count[key] += 1
                spelling[key][x["word"]] += 1
                first.setdefault(key, f"{f}:{x['line']}")
    order = list(first)
    keys = sorted(count, key=lambda k: (-count[k], order.index(k)))[:MAX_CANDIDATES]
    return [(spelling[k].most_common(1)[0][0], count[k], first[k]) for k in keys]


def term_list(rows):
    lines = [f"# {w}\tTN rule 1.5 category ?\t{n} {'use' if n == 1 else 'uses'}, first: {where}"
             for w, n, where in rows]
    return HEADER + ("\n" + "\n".join(lines) + "\n" if lines else "")


def main(argv):
    if any(a in ("-h", "--help") for a in argv):
        print(__doc__.strip())
        return 0
    bad = [a for a in argv if a != "--dry-run"]
    if bad:
        print(f"sternly init: unknown argument {bad[0]}. Usage: sternly init [--dry-run]", file=sys.stderr)
        return 2
    dry = "--dry-run" in argv
    here = pathlib.Path(os.getcwd()).resolve()
    top = git_lines(here, "rev-parse", "--show-toplevel")
    if not top or pathlib.Path(top[0]).resolve() != here:
        print("sternly init: run it at the top level of a git repo.", file=sys.stderr)
        return 2
    top = here
    md = markdown_files(top)

    old_cfg = None
    if (top / CONFIG).exists():
        try:
            old_cfg = json.loads((top / CONFIG).read_text())
        except ValueError:
            old_cfg = {}
        old_cfg = old_cfg if isinstance(old_cfg, dict) else {}
    cfg = old_cfg if old_cfg is not None else config_for(top, md)
    glossaries = cfg.get("glossary") or []
    glossaries = [glossaries] if isinstance(glossaries, str) else [g for g in glossaries if isinstance(g, str)]
    terms = cfg.get("terms") or []
    terms = [terms] if isinstance(terms, str) else [t for t in terms if isinstance(t, str)]

    d = cfg.get("dictionary")
    dict_path = top / pathlib.Path(d).expanduser() if isinstance(d, str) else L.DICT_PATH
    lex = None
    if dict_path.is_file():
        lex = L.Lexicon(json.loads(dict_path.read_text()))

    writes, kept = [], []
    if old_cfg is None:
        writes.append((CONFIG, json.dumps(cfg, indent=2) + "\n", None))
    else:
        kept.append(CONFIG)
    if (top / TERMS).exists():
        kept.append(TERMS)
    else:
        rows = candidates(lex, top, md, glossaries, terms) if lex else []
        note = f"{len(rows)} candidates" if lex else "only the header: no dictionary"
        writes.append((TERMS, term_list(rows), note))

    if dry:
        print("sternly init: a dry run. It writes nothing.")
    for rel, text, note in writes:
        extra = f" ({note})" if note else ""
        if dry:
            print(f"\nIt would write {rel}{extra}:")
            for line in text.splitlines():
                print(f"  {line}")
        else:
            (top / rel).parent.mkdir(parents=True, exist_ok=True)
            (top / rel).write_text(text)
            print(f"Wrote {rel}{extra}.")
    for rel in kept:
        print(f"Did not touch {rel}: it is there.")

    steps = []
    if lex is None:
        steps.append(f"The dictionary is not at {dict_path}. Make it from your PDF of ASD-STE100 Issue 9: "
                     "sternly build-dictionary <PDF>")
        if TERMS not in kept:
            steps.append(f"Then remove {TERMS} and run sternly init again to get the candidates.")
    if TERMS not in terms:
        steps.append(f'{CONFIG} does not name {TERMS} in "terms". Add it.')
    if TERMS not in kept:
        steps.append(f'Open {TERMS}. For each real technical name, remove the "# " and give the category. '
                     "Delete the other lines.")
    steps.append("Run sternly lint <file> on a Markdown file to see the result.")
    steps.append(f"Commit {CONFIG} and {TERMS}.")
    print("\nNext steps:")
    for i, s in enumerate(steps, 1):
        print(f"  {i}. {s}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
