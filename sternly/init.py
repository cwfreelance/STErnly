"""init.py: set up STErnly in a git repo. Run it at the top level of the repo.

Usage: sternly init [--dry-run] [--files GLOB ...] [--no-files] [--mode block|report]
                    [--level strict|standard|lite] [--glossary FILE ...] [--no-glossary]
                    [--glossary-exclude TEXT ...]

It writes .sternly.json when the repo has none. The term list of init is the first file of "terms" in
the config, or docs/ste-terms.tsv when the config has no "terms" (a new config names that file). When
the term list is not there, init writes it with the candidates for technical names. A candidate is a
word of the tracked Markdown files that the linter does not find in the dictionary. A word of a term
list or a glossary of the config is not a candidate. Each candidate is a comment, so that a person
must approve it. When the config names the term list and the file is there, init does not change the
file. It prints the candidates as lines of a term list. It never writes over a file. It writes no
other file of "terms" or "glossary": when one of them is not there, the next steps name it. --dry-run
prints what it would write and writes nothing.

The options give the values of a new config. With none of them, "files" gets each folder that has
a tracked Markdown file, in the mode report, and "glossary" gets GLOSSARY.md when it is there.
--files GLOB      a path glob for "files". Give it one time for each glob.
--no-files        no "files": the hook checks no Markdown file.
--mode MODE       the mode of "files": report (the default) or block.
--level LEVEL     the "level" of the config.
--glossary FILE   a glossary file for "glossary". Give it one time for each file.
--no-glossary     no "glossary", also when GLOSSARY.md is there.
--glossary-exclude TEXT   a bold text of a glossary file that is not a technical name, for
                  "glossary-exclude". Give it one time for each text.

A relative "dictionary" path of the config starts at the main worktree of the repo, as for the hook.

Exit code 0 when it is done, 2 when the directory is not the top level of a git repo, an option is
not correct, or the config is not correct.
"""
import argparse
import collections
import json
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import guard  # noqa: E402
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


def config_for(top, md, opts):
    folders = sorted({f.split("/")[0] for f in md if "/" in f}
                     - SKIP_FOLDERS, key=lambda d: (d != "docs", d))
    folders = [d for d in folders if not d.startswith(".")]
    cfg = {"terms": [TERMS]}
    glossaries = opts.glossary if opts.glossary is not None else [GLOSSARY] if (top / GLOSSARY).is_file() else []
    if glossaries:
        cfg["glossary"] = glossaries
        if opts.glossary_exclude:
            cfg["glossary-exclude"] = opts.glossary_exclude
    if opts.no_files:
        groups = []
    elif opts.files is not None:
        groups = [{"paths": opts.files, "mode": opts.mode}]
    else:
        groups = [{"paths": [f"{d}/**/*.md"], "mode": opts.mode} for d in folders]
    if groups:
        cfg["files"] = groups
    if opts.level and opts.level != "standard":
        cfg["level"] = opts.level
    cfg["records"] = {"limits": {"pr-body": 300, "issue-body": 400, "comment": 120}}
    return cfg


def candidates(lex, top, md, glossaries, terms=(), exclude=()):
    """(word, uses, first place) for the words that the linter reports as not in the dictionary or
    as a probable proper noun. The most frequent first. A word that a glossary or a term list of
    the config has is not a candidate."""
    claims = L.Claims()
    for g in glossaries:
        if (top / g).is_file():
            L.load_glossary(claims, top / g, exclude)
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


def candidate_lines(rows):
    """The lines of a term list for the candidates: each one is a comment."""
    return [f"# {w}\tTN rule 1.5 category ?\t{n} {'use' if n == 1 else 'uses'}, first: {where}"
            for w, n, where in rows]


def term_list(rows):
    lines = candidate_lines(rows)
    return HEADER + ("\n" + "\n".join(lines) + "\n" if lines else "")


def main(argv):
    if any(a in ("-h", "--help") for a in argv):
        print(__doc__.strip())
        return 0
    ap = argparse.ArgumentParser(prog="sternly init", add_help=False)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--files", action="append", metavar="GLOB")
    ap.add_argument("--no-files", action="store_true")
    ap.add_argument("--mode", choices=("block", "report"), default="report")
    ap.add_argument("--level", choices=("strict", "standard", "lite"))
    ap.add_argument("--glossary", action="append", metavar="FILE")
    ap.add_argument("--no-glossary", action="store_true")
    ap.add_argument("--glossary-exclude", action="append", metavar="TEXT")
    opts = ap.parse_args(argv)
    if opts.files and opts.no_files:
        ap.error("give --files or --no-files, not the two")
    if opts.glossary and opts.no_glossary:
        ap.error("give --glossary or --no-glossary, not the two")
    if opts.no_glossary:
        opts.glossary = []
    dry = opts.dry_run
    given = sorted({a.split("=")[0] for a in argv} & {"--files", "--no-files", "--mode", "--level", "--glossary", "--no-glossary",
                                                       "--glossary-exclude"})
    here = pathlib.Path(os.getcwd()).resolve()
    top = git_lines(here, "rev-parse", "--show-toplevel")
    if not top or pathlib.Path(top[0]).resolve() != here:
        print("sternly init: run it at the top level of a git repo.", file=sys.stderr)
        return 2
    top = here
    md = markdown_files(top)
    for g in opts.glossary or []:
        if not (top / g).is_file():
            print(f"sternly init: the glossary file {g} is not there.", file=sys.stderr)
            return 2

    old_cfg = None
    if (top / CONFIG).exists():
        try:
            old_cfg = json.loads((top / CONFIG).read_text())
        except ValueError:
            old_cfg = {}
        old_cfg = old_cfg if isinstance(old_cfg, dict) else {}
    cfg = old_cfg if old_cfg is not None else config_for(top, md, opts)
    try:    # the dictionary of the hook: a relative path starts at the main worktree
        dict_path = guard.Rules(cfg, top, guard.repo_at(top).checkout).dictionary
    except guard.ConfigError as e:
        print(f"sternly init: the config is not correct. {CONFIG}: {e}", file=sys.stderr)
        return 2
    glossaries = cfg.get("glossary") or []
    glossaries = [glossaries] if isinstance(glossaries, str) else [g for g in glossaries if isinstance(g, str)]
    terms = cfg.get("terms") or []
    terms = [terms] if isinstance(terms, str) else [t for t in terms if isinstance(t, str)]

    lex = None
    if dict_path.is_file():
        lex = L.Lexicon(json.loads(dict_path.read_text()))

    writes, kept, shown = [], [], None
    if old_cfg is None:
        writes.append((CONFIG, json.dumps(cfg, indent=2) + "\n", None))
    else:
        kept.append(CONFIG)
    target = terms[0] if terms else TERMS       # the term list of init: the first one of the config
    exclude = cfg.get("glossary-exclude") or []
    exclude = [exclude] if isinstance(exclude, str) else [x for x in exclude if isinstance(x, str)]
    if (top / target).exists():
        kept.append(target)
        if lex and terms:       # the config names the term list: show the candidates that no list has
            shown = candidates(lex, top, md, glossaries, terms, exclude)
    else:
        rows = candidates(lex, top, md, glossaries, terms, exclude) if lex else []
        note = f"{len(rows)} candidates" if lex else "only the header: no dictionary"
        writes.append((target, term_list(rows), note))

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
    if old_cfg is not None and given:
        print(f"{CONFIG} is there, so {', '.join(given)} changed nothing. Change the file to change the config.")
    if shown is not None:
        print(f"\n{len(shown)} candidates are not in a term list or a glossary of {CONFIG}" + (":" if shown else "."))
        for line in candidate_lines(shown):
            print(f"  {line}")

    steps = []
    if lex is None:
        steps.append(f"The dictionary is not there ({dict_path}). In Claude Code, type /sternly:setup to make it "
                     "from your PDF of ASD-STE100 Issue 9. In a terminal: sternly build-dictionary <PDF>")
        if target not in kept:
            steps.append(f"Then remove {target} and run sternly init again to get the candidates.")
        elif terms:
            steps.append("Then run sternly init again to get the candidates.")
    missing = [x for x in terms + glossaries if x != target and not (top / x).is_file()]
    if missing:     # init writes only the first term list
        steps.append(f"{CONFIG} names a file that is not there ({', '.join(missing)}). The hook stops each command "
                     f"while the file is not there. Make the file, or remove its name from {CONFIG}.")
    if not terms:
        steps.append(f'{CONFIG} does not name {TERMS} in "terms". Add it.')
    if not cfg.get("files"):
        steps.append(f'The hook checks no Markdown file, because {CONFIG} has no "files". To check the Markdown '
                     f'files of docs, add this to {CONFIG}: "files": ["docs/**/*.md"]')
    if target not in kept:
        steps.append(f'Open {target}. For each real technical name, remove the "# " and give the category. '
                     "Delete the other lines.")
    elif shown:
        steps.append(f"Copy the line of each real technical name of the candidates above to {target}. "
                     'Remove the "# " and give the category.')
    steps.append("Run sternly lint <file> on a Markdown file to see the result.")
    if top in (top / target).resolve().parents:
        steps.append(f"Commit {CONFIG} and {target}.")
    else:
        steps.append(f"Commit {CONFIG}. git cannot commit {target} here: the file is not in this repo.")
    print("\nNext steps:")
    for i, s in enumerate(steps, 1):
        print(f"  {i}. {s}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
