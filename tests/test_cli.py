#!/usr/bin/env python3
"""Tests for `sternly word`, `sternly lint`, `sternly init`, and `sternly build-dictionary`.
Run: python3 tests/test_cli.py

The tests need git and Python only. They use the small dictionary of fixture.py (not the dictionary of
the standard), and git repos in a temporary folder. The tests of build-dictionary need no network and
no PDF: they use a fake pymupdf, a fake uv, and a fake wheel.
"""
import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import fixture  # noqa: E402

CLI = str(ROOT / "bin" / "sternly")
GIT = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]

tmp = pathlib.Path(tempfile.mkdtemp(prefix="sternly-cli-test-")).resolve()
DICT = tmp / "dictionary.json"
fixture.write_dictionary(DICT)
ENV = dict(os.environ, STERNLY_DICTIONARY=str(DICT), HOME=str(tmp / "home"))
NO_DICT = dict(ENV, STERNLY_DICTIONARY=str(tmp / "missing.json"))

failed = total = 0


def check(name, cond, detail=""):
    global failed, total
    total += 1
    if cond:
        print(f"ok    {name}")
    else:
        failed += 1
        print(f"FAIL  {name}\n      {detail}")


def sternly(cwd, *args, env=None):
    p = subprocess.run([sys.executable, CLI] + list(args), cwd=str(cwd), env=env or ENV,
                       capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def make_repo(name, files):
    """A git repo with these files (path -> text), all of them added to the index."""
    d = tmp / name
    d.mkdir()
    for rel, text in files.items():
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_text(text)
    subprocess.run(["git", "-C", str(d)] + GIT + ["init", "-q"], check=True)
    subprocess.run(["git", "-C", str(d)] + GIT + ["add", "."], check=True)
    return d


# ---------- sternly word ----------

WORDS = make_repo("words", {
    ".sternly.json": json.dumps({"terms": ["docs/terms.tsv"], "glossary": ["GLOSSARY.md"]}),
    "docs/terms.tsv": "# term<TAB>category<TAB>note\nPostgres\tTN rule 1.5 category 19\tdatabase system\n",
    "GLOSSARY.md": "**Ledger**: a list of records.\n",
})

code, out = sternly(WORDS, "word", "show")
check("word: an approved word", code == 0 and "show: approved" in out and "SHOW (v)" in out
      and "SHOWS, SHOWED" in out, out)

code, out = sternly(WORDS, "word", "shows", "tests")
check("word: a listed form and a plural are approved", code == 0 and "shows: approved (a form of SHOW)" in out
      and "tests: approved (a form of TEST)" in out, out)

code, out = sternly(WORDS, "word", "showing")
check("word: an -ing form is not approved", code == 1 and "-ing form" in out and "3.5" in out, out)

code, out = sternly(WORDS, "word", "now")
check("word: a word that is not approved gives the alternatives", code == 1 and "now: not approved" in out
      and "AT THIS TIME" in out, out)

code, out = sternly(WORDS, "word", "Postgres", "Ledger")
check("word: claimed in the term list and the glossary", code == 0
      and "Postgres: claimed in docs/terms.tsv" in out and "Ledger: claimed in GLOSSARY.md" in out, out)

code, out = sternly(WORDS, "word", "frobnicator")
check("word: a word that is not in the dictionary", code == 1 and "not in the dictionary" in out
      and "term list" in out, out)

code, out = sternly(WORDS, "word", "show", "now")
check("word: one word that is not approved gives exit code 1", code == 1, out)

code, out = sternly(WORDS, "word", "makes sure")
check("word: a phrase in quotes, with a form", code == 0 and "makes sure: approved" in out
      and "MAKE SURE (v)" in out, out)

code, out = sternly(WORDS, "word", "the test now")
check("word: a phrase that is not in the dictionary is checked word by word",
      code == 1 and "the: approved" in out and "now: not approved" in out, out)

code, out = sternly(WORDS, "word", "colour")
check("word: British spelling gives the American spelling, as the linter does", code == 1
      and "British spelling" in out and "“color”" in out and "term list" not in out, out)

code, out = sternly(WORDS, "word", "don't", "it's")
check("word: a contraction is not approved", code == 1 and out.count("a contraction") == 2 and "4.2" in out, out)

code, out = sternly(WORDS, "word", "user's")
check("word: a possessive form is approved", code == 0 and "user's: approved" in out, out)

code, out = sternly(WORDS, "word", "he")
check("word: a gender-specific word is not approved", code == 1 and "GR-7" in out and "term list" not in out, out)

code, out = sternly(WORDS, "word", "seven", "twenty-one")
check("word: a spelled number is approved", code == 0 and "seven: approved: a number" in out
      and "twenty-one: approved" in out, out)

code, out = sternly(WORDS, "word", "musts")
check("word: a form of a verb with no printed forms is a check, not an error", code == 0
      and "confirm the form" in out and "MUST (v)" in out, out)

EXCL = make_repo("excl", {
    ".sternly.json": json.dumps({"glossary": ["GLOSSARY.md"], "glossary-exclude": ["Frobnicator"]}),
    "GLOSSARY.md": "**Ledger**: a list of records.\n\nThis is **frobnicator** text.\n",
    "docs/a.md": "The Ledger shows the frobnicator.\n",
})
code, out = sternly(EXCL, "word", "Ledger", "frobnicator")
check("glossary-exclude: word does not give the bold text as a claimed term", code == 1
      and "Ledger: claimed in GLOSSARY.md" in out and "frobnicator: not in the dictionary" in out, out)
code, out = sternly(EXCL, "lint", "docs/a.md", "--brief")
check("glossary-exclude: lint reports the bold text and accepts the term", "“frobnicator” is not in the dictionary" in out
      and "Ledger" not in out, out)
(EXCL / "c.md").write_text("The Ledger shows the frobnicator now.\n")
code, out = sternly(EXCL, "check", "comment", "c.md")
check("glossary-exclude: the hook check reads it from the config", code == 1 and "“now”" in out and "not correct" not in out, out)
(EXCL / ".sternly.json").write_text(json.dumps({"glossary": ["GLOSSARY.md"], "glossary-exclude": 3}))
code, out = sternly(EXCL, "word", "Ledger")
check("glossary-exclude: a value that is not a text or a list is an error of the config", code == 2
      and "glossary-exclude" in out, out)

LEVEL_KEY = make_repo("levelkey", {".sternly.json": json.dumps({"rule-levels": {"contractions": "off"}})})
code, out = sternly(LEVEL_KEY, "word", "show")
check("rule-levels: a key that is not known is an error of the config", code == 2
      and '"rule-levels": "contractions" is not a type of finding' in out
      and 'The nearest known key is "contraction"' in out and "The types of finding: " in out, out)

code, out = sternly(tmp, "word", "show")
check("word: outside a repo it uses the dictionary only", code == 0 and "show: approved" in out, out)

# The skill setup tells a missing dictionary from a config that is not correct by these texts.
MISSING = ["sternly: the dictionary is not there", "/sternly:setup", "sternly build-dictionary <PDF>"]
code, out = sternly(WORDS, "word", "show", env=NO_DICT)
check("word: a missing dictionary gives exit code 2, and the message tells the two ways to make it", code == 2
      and all(m in out for m in MISSING), out)

code, out = sternly(WORDS, "lint", "GLOSSARY.md", env=NO_DICT)
check("lint: a missing dictionary gives exit code 2, and the message tells the two ways to make it", code == 2
      and all(m.replace("sternly: ", "") in out for m in MISSING), out)

BAD_CFG = make_repo("badcfg", {".sternly.json": "{"})
code, out = sternly(BAD_CFG, "word", "show")
check("word: a config that is not correct gives exit code 2, with a different message",
      code == 2 and "the config is not correct" in out and "the dictionary is not there" not in out, out)


# ---------- sternly lint ----------

def lint_levels(cwd, *args):
    """sternly lint --json: type of finding -> the severities of its findings."""
    code, out = sternly(cwd, "lint", *args, "--json")
    try:
        found = json.loads(out)["files"][0]["findings"]
    except ValueError:
        return out
    levels = {}
    for f in found:
        levels.setdefault(f["type"], []).append(f["severity"])
    return levels


EXTRA = "Acme\tTN rule 1.5 category 19\tcompany\n"
LEVEL_DOC = "The test shows the endpoint. It's good.\n"
STRICT = {"not-in-dictionary": ["error"], "contraction": ["check"]}
STANDARD = {"not-in-dictionary": ["check"], "contraction": ["error"]}
LEVEL = make_repo("level", {
    ".sternly.json": json.dumps({"level": "strict", "rule-levels": {"contraction": "check"}}),
    "extra.tsv": EXTRA, "GLOSSARY.md": "**Ledger**: a list of records.\n", "docs/a.md": LEVEL_DOC,
})
for args in [[], ["--terms", "extra.tsv"], ["--terms=extra.tsv"], ["--allow", "extra.tsv"],
             ["--glossary", "GLOSSARY.md"], ["--dictionary", str(DICT)]]:
    got = lint_levels(LEVEL, *args, "docs/a.md")
    check("lint: the level and the rule-levels of the config apply: "
          + (" ".join(args).replace(str(DICT), "DICT") or "no option"), got == STRICT, got)
got = lint_levels(LEVEL, "--terms", "extra.tsv", "--level", "standard", "docs/a.md")
check("lint: --level on the command line has priority over the config", got == STANDARD, got)
got = lint_levels(LEVEL, "--terms", "extra.tsv", "--rule", "contraction=error", "docs/a.md")
check("lint: --rule on the command line has priority over the config", got == STANDARD, got)

BAD_LEVEL = make_repo("badlevel", {".sternly.json": json.dumps({"level": "loose"}), "extra.tsv": EXTRA,
                                   "docs/a.md": LEVEL_DOC})
code, out = sternly(BAD_LEVEL, "lint", "--terms", "extra.tsv", "docs/a.md")
check("lint: a config that is not correct stops the command with exit code 2, also with --terms", code == 2
      and "sternly: the config is not correct." in out and '"level"' in out, out)
BAD_RULE_KEY = make_repo("badrulekey", {
    ".sternly.json": json.dumps({"level": "strict", "rule-levels": {"contractions": "check"}}),
    "extra.tsv": EXTRA, "GLOSSARY.md": "**Ledger**: a list of records.\n", "docs/a.md": LEVEL_DOC,
})
for args in [[], ["--terms", "extra.tsv"], ["--glossary", "GLOSSARY.md"], ["--dictionary", str(DICT)],
             ["--level", "lite"], ["--rule", "contraction=off"]]:
    code, out = sternly(BAD_RULE_KEY, "lint", *args, "docs/a.md")
    check("lint: a key of rule-levels that is not known stops the command with exit code 2: "
          + (" ".join(args).replace(str(DICT), "DICT") or "no option"), code == 2
          and "sternly: the config is not correct." in out
          and '"rule-levels": "contractions" is not a type of finding' in out
          and 'The nearest known key is "contraction"' in out and "TOTAL" not in out, out)

(tmp / "extra.tsv").write_text(EXTRA)
(tmp / "a.md").write_text(LEVEL_DOC)
got = lint_levels(tmp, "--terms", "extra.tsv", "a.md")
check("lint: outside a repo, --terms works as before", got == STANDARD, got)
NO_CONFIG = make_repo("noconfig", {"extra.tsv": EXTRA, "docs/a.md": LEVEL_DOC})
got = lint_levels(NO_CONFIG, "--terms", "extra.tsv", "docs/a.md")
check("lint: in a repo with no config, --terms works as before", got == STANDARD, got)

(WORDS / "docs/claims.md").write_text("The Postgres test shows the endpoint. The Kubernetes test reads the Ledger. "
                                      "The test is showing the result.\n")
code, out = sternly(WORDS, "lint", "docs/claims.md")
check("lint: the messages and the list of claims say term list, not allow-list", "allow-list" not in out
      and out.count("in the term list") == 3 and "[term list] Postgres" in out and "[glossary] Ledger" in out, out)
code, out = sternly(tmp, "lint", "--help")
check("lint --help: the option --terms says term list", code == 0 and "term list" in out
      and "allow-list" not in out, out)
code, out = sternly(WORDS, "lint", "docs/claims.md", "--json")
try:
    data = json.loads(out)
    sources = {c["term"]: c["source"] for c in data["files"][0]["claimed"]}
except ValueError:
    data, sources = {}, {}
check("lint --json: the key allow_list_terms and the source allow-list do not change",
      data.get("allow_list_terms") == 1 and sources.get("Postgres") == "allow-list"
      and sources.get("Ledger") == "glossary", out)

(tmp / "attribution.md").write_text("The test shows the result.\n\n"
                                    "\U0001F916 Generated with [Claude Code](https://claude.com/claude-code)\n")
got = lint_levels(tmp, "attribution.md")
check("lint: the attribution line of Claude Code gets no finding", got == {}, got)


# ---------- sternly init ----------

DOC = ("# Start\n\nThe Kubernetes test shows the result. Kubernetes reads the frobnicator.\n\n"
       "The Kubernetes user reads it. The Ledger has a line.\n")


def fresh(name, extra=None):
    files = {"docs/guide.md": DOC, "src/notes.md": "The test has a line.\n", "README.md": "The test.\n",
             "examples/x.md": "The test.\n", "tests/y.md": "The test.\n", ".github/z.md": "The test.\n"}
    files.update(extra or {})
    return make_repo(name, files)


def tree(d):
    return sorted(str(p.relative_to(d)) for p in d.rglob("*") if ".git" not in p.parts)


FRESH = fresh("fresh", {"GLOSSARY.md": "**Ledger**: a test.\n"})
code, out = sternly(FRESH, "init")
cfg = json.loads((FRESH / ".sternly.json").read_text()) if (FRESH / ".sternly.json").is_file() else {}
check("init: a fresh repo gets the config", code == 0 and cfg == {
    "terms": ["docs/ste-terms.tsv"], "glossary": ["GLOSSARY.md"],
    "files": [{"paths": ["docs/**/*.md"], "mode": "report"}, {"paths": ["src/**/*.md"], "mode": "report"}],
    "records": {"limits": {"pr-body": 300, "issue-body": 400, "comment": 120}}}, f"{code} {cfg}\n{out}")
check("init: the config has two spaces of indent", (FRESH / ".sternly.json").read_text().startswith('{\n  "terms"'))
terms = (FRESH / "docs/ste-terms.tsv").read_text() if (FRESH / "docs/ste-terms.tsv").is_file() else ""
rows = [l for l in terms.splitlines() if "\t" in l and "category ?" in l]
check("init: the candidates are comments, the most frequent first",
      len(rows) == 2 and rows[0] == "# Kubernetes\tTN rule 1.5 category ?\t3 uses, first: docs/guide.md:3"
      and rows[1] == "# frobnicator\tTN rule 1.5 category ?\t1 use, first: docs/guide.md:3", terms)
check("init: a glossary term is not a candidate", "Ledger" not in terms, terms)
check("init: the header tells how to approve a name", 'remove the "# "' in terms and "term<TAB>category" in terms)
check("init: it prints what it wrote and the next steps", "Wrote .sternly.json" in out
      and "Wrote docs/ste-terms.tsv" in out and "Next steps" in out, out)

NO_GLOSSARY = fresh("noglossary")
sternly(NO_GLOSSARY, "init")
cfg = json.loads((NO_GLOSSARY / ".sternly.json").read_text())
check("init: no glossary key when there is no GLOSSARY.md", "glossary" not in cfg, cfg)

ROOT_ONLY = make_repo("rootonly", {"README.md": "The test.\n"})
sternly(ROOT_ONLY, "init")
cfg = json.loads((ROOT_ONLY / ".sternly.json").read_text())
check("init: no files key when no folder has Markdown", "files" not in cfg, cfg)

HAS_CONFIG = fresh("hasconfig", {".sternly.json": "{}\n"})
code, out = sternly(HAS_CONFIG, "init")
check("init: a repo with a config keeps it", code == 0 and (HAS_CONFIG / ".sternly.json").read_text() == "{}\n"
      and "Did not touch .sternly.json" in out and (HAS_CONFIG / "docs/ste-terms.tsv").is_file(), out)
check("init: it says when the config does not name the term list", 'does not name docs/ste-terms.tsv' in out, out)

OLD_TERMS = "Kubernetes\tTN rule 1.5 category 19\tcontainer system\n"
OWN_TERMS = fresh("ownterms", {".sternly.json": json.dumps({"terms": ["terms.tsv"]}), "terms.tsv": OLD_TERMS})
code, out = sternly(OWN_TERMS, "init")
rows = [l.strip() for l in out.splitlines() if "category ?" in l]
check("init: a term of a term list of the config is not a candidate", code == 0 and rows
      and not any("Kubernetes" in r for r in rows) and "# frobnicator\t" in out, out)
check("init: the term list of the config is there: it keeps it, writes no second one, and prints the candidates",
      (OWN_TERMS / "terms.tsv").read_text() == OLD_TERMS and not (OWN_TERMS / "docs/ste-terms.tsv").exists()
      and "Did not touch terms.tsv: it is there." in out
      and "  # frobnicator\tTN rule 1.5 category ?\t1 use, first: docs/guide.md:3\n" in out, out)
check("init: the next steps name the term list of the config, and not docs/ste-terms.tsv",
      "docs/ste-terms.tsv" not in out and "candidates above to terms.tsv" in out and "Open " not in out
      and "Commit .sternly.json and terms.tsv." in out, out)

NAMED = fresh("named", {".sternly.json": json.dumps({"terms": ["lists/terms.tsv"]})})
code, out = sternly(NAMED, "init")
terms = (NAMED / "lists/terms.tsv").read_text() if (NAMED / "lists/terms.tsv").is_file() else ""
check("init: the term list of the config is not there: it writes it with the candidates, and no second one", code == 0
      and terms.startswith("# The term list of STErnly") and "# Kubernetes\t" in terms
      and not (NAMED / "docs/ste-terms.tsv").exists() and "Wrote lists/terms.tsv (" in out, out)
check("init: the next steps name the term list that it wrote", "docs/ste-terms.tsv" not in out
      and "Open lists/terms.tsv." in out and "Commit .sternly.json and lists/terms.tsv." in out, out)
NAMED_NO_DICT = fresh("namednodict", {".sternly.json": json.dumps({"terms": ["terms.tsv"]})})
code, out = sternly(NAMED_NO_DICT, "init", env=NO_DICT)
check("init: with no dictionary, the next steps name the term list of the config", code == 0
      and (NAMED_NO_DICT / "terms.tsv").is_file() and "docs/ste-terms.tsv" not in out
      and "Then remove terms.tsv and run sternly init again" in out, out)
code, out = sternly(OWN_TERMS, "init", env=NO_DICT)
check("init: with no dictionary and the term list of the config there, it says to run init again", code == 0
      and "category ?" not in out and "Then run sternly init again to get the candidates." in out
      and "Then remove" not in out, out)

TWO = fresh("two", {".sternly.json": json.dumps({"terms": ["first.tsv", "second.tsv"]}), "second.tsv": OLD_TERMS})
code, out = sternly(TWO, "init")
terms = (TWO / "first.tsv").read_text() if (TWO / "first.tsv").is_file() else ""
check("init: with two term lists, it writes the first, and a term of the second is not a candidate", code == 0
      and "# frobnicator\t" in terms and "Kubernetes" not in terms and (TWO / "second.tsv").read_text() == OLD_TERMS
      and not (TWO / "docs/ste-terms.tsv").exists() and "Commit .sternly.json and first.tsv." in out
      and "names a file that is not there" not in out, out)
(TWO / "first.tsv").write_text("frobnicator\tTN rule 1.5 category 19\ta test tool\n")
code, out = sternly(TWO, "init")
rows = [l.strip() for l in out.splitlines() if "category ?" in l]
check("init: with two term lists that are there, a candidate is in neither of them", code == 0 and rows
      and not any("Kubernetes" in r or "frobnicator" in r for r in rows) and not (TWO / "docs/ste-terms.tsv").exists()
      and "candidates above to first.tsv" in out, out)

# The hook stops each command while the config names a file that is not there. init writes only the first term list.
NOT_THERE = '.sternly.json names a file that is not there (second.tsv, GLOSSARY.md). The hook stops each command'
for dry in ([], ["--dry-run"]):
    TWO_MISSING = fresh("twomissing" + "".join(dry), {".sternly.json": json.dumps(
        {"terms": ["first.tsv", "second.tsv"], "glossary": ["GLOSSARY.md"]})})
    code, out = sternly(TWO_MISSING, "init", *dry)
    check(f"init{' --dry-run' if dry else ''}: the next steps name each other file of the config that is not there", code == 0
          and (TWO_MISSING / "first.tsv").is_file() != bool(dry) and not (TWO_MISSING / "second.tsv").exists()
          and NOT_THERE in out, out)

for name, value in (("outabs", str(tmp / "outabs-terms.tsv")), ("outrel", "../outrel-terms.tsv")):
    OUTSIDE = fresh(name, {".sternly.json": json.dumps({"terms": [value]})})
    code, out = sternly(OUTSIDE, "init")
    check(f"init: a term list that is not in the repo is not in the commit step: {value.replace(str(tmp), 'TMP')}",
          code == 0 and (tmp / f"{name}-terms.tsv").is_file() and "Commit .sternly.json and" not in out
          and f"Commit .sternly.json. git cannot commit {value} here: the file is not in this repo." in out, out)

for name, extra in (("drynamed", {}), ("drynamedthere", {"terms.tsv": OLD_TERMS})):
    D = fresh(name, dict(extra, **{".sternly.json": json.dumps({"terms": ["terms.tsv"]})}))
    before = tree(D)
    code, out = sternly(D, "init", "--dry-run")
    check(f"init --dry-run with the term list of the config {'there' if extra else 'not there'} writes nothing",
          code == 0 and tree(D) == before and "# frobnicator\t" in out and "docs/ste-terms.tsv" not in out
          and ("It would write terms.tsv" not in out if extra else "It would write terms.tsv" in out)
          and (not extra or (D / "terms.tsv").read_text() == OLD_TERMS), out)

HAS_TERMS = fresh("hasterms", {"docs/ste-terms.tsv": OLD_TERMS})
code, out = sternly(HAS_TERMS, "init")
check("init: a repo with a term list keeps it", code == 0
      and (HAS_TERMS / "docs/ste-terms.tsv").read_text() == OLD_TERMS
      and "Did not touch docs/ste-terms.tsv" in out and (HAS_TERMS / ".sternly.json").is_file(), out)
check("init: the new config names the term list that is there, so it prints the candidates", "# frobnicator\t" in out
      and "Kubernetes\tTN rule 1.5 category ?" not in out and "Commit .sternly.json and docs/ste-terms.tsv." in out, out)

DRY = fresh("dry")
before = tree(DRY)
code, out = sternly(DRY, "init", "--dry-run")
check("init --dry-run writes nothing", code == 0 and tree(DRY) == before, f"{before} {tree(DRY)}")
check("init --dry-run prints what it would write", "It would write .sternly.json" in out
      and '"mode": "report"' in out and "# Kubernetes\tTN rule 1.5 category ?" in out, out)

NODICT = fresh("nodict")
code, out = sternly(NODICT, "init", env=NO_DICT)
terms = (NODICT / "docs/ste-terms.tsv").read_text() if (NODICT / "docs/ste-terms.tsv").is_file() else ""
check("init: with no dictionary it writes the config and only the header", code == 0
      and (NODICT / ".sternly.json").is_file() and terms and "category ?\t" not in terms
      and all(l.startswith("#") for l in terms.splitlines()), terms)
check("init: with no dictionary it tells the two ways to make it", "The dictionary is not there (" in out
      and "/sternly:setup" in out and "sternly build-dictionary <PDF>" in out, out)

# A relative "dictionary" starts at the main worktree, as for the hook. Only the main worktree has the file.
WT_MAIN = fresh("wtmain", {".sternly.json": json.dumps({"dictionary": "local/dictionary.json"}), ".gitignore": "local/\n"})
subprocess.run(["git", "-C", str(WT_MAIN)] + GIT + ["commit", "-q", "-m", "x"], check=True)
(WT_MAIN / "local").mkdir()
shutil.copy(str(DICT), str(WT_MAIN / "local" / "dictionary.json"))
(tmp / "home").mkdir(exist_ok=True)
shutil.copy(str(DICT), str(tmp / "home" / "dictionary.json"))
LINKED = tmp / "wtlinked"
subprocess.run(["git", "-C", str(WT_MAIN), "worktree", "add", "-q", str(LINKED)], check=True, capture_output=True)
for where in (WT_MAIN, LINKED):
    for value, kind in (("local/dictionary.json", "a relative path"), (str(DICT), "an absolute path"),
                        ("~/dictionary.json", "a path with ~"), (None, "no dictionary key")):
        (where / ".sternly.json").write_text(json.dumps({} if value is None else {"dictionary": value}))
        code, out = sternly(where, "init", "--dry-run", env=ENV if value is None else NO_DICT)
        check(f"init: in the {'main' if where == WT_MAIN else 'linked'} worktree it finds the dictionary that "
              f"the hook finds: {kind}", code == 0 and "# Kubernetes\t" in out and "no dictionary" not in out, out)
    (where / ".sternly.json").write_text(json.dumps({"dictionary": "local/dictionary.json"}))
code, out = sternly(LINKED, "init", env=NO_DICT)
terms = (LINKED / "docs/ste-terms.tsv").read_text() if (LINKED / "docs/ste-terms.tsv").is_file() else ""
check("init: in a linked worktree, a relative dictionary path starts at the main worktree", code == 0
      and "# Kubernetes\t" in terms and "no dictionary" not in out
      and sternly(LINKED, "word", "show", env=NO_DICT)[0] == 0, out)

BAD_CONFIG = fresh("badconfig", {".sternly.json": json.dumps({"level": "loose"})})
code, out = sternly(BAD_CONFIG, "init")
check("init: a config that is not correct gives exit code 2 and writes nothing", code == 2
      and "not correct" in out and '"level"' in out and not (BAD_CONFIG / "docs/ste-terms.tsv").exists(), out)

check("init: with folders that have Markdown, it does not say that the hook checks no file",
      "checks no Markdown file" not in sternly(fresh("withfolders"), "init")[1])

EMPTY = make_repo("empty", {"x.txt": "x\n"})
code, out = sternly(EMPTY, "init")
check("init: with no files key, the next steps say that the hook checks no Markdown file", code == 0
      and "The hook checks no Markdown file" in out and '"files": ["docs/**/*.md"]' in out, out)

OPTS = fresh("opts", {"CONTEXT.md": "**Ledger**: a test.\n"})
code, out = sternly(OPTS, "init", "--files", "docs/**/*.md", "--files", "*.md", "--mode", "block",
                    "--level", "lite", "--glossary", "CONTEXT.md")
cfg = json.loads((OPTS / ".sternly.json").read_text()) if (OPTS / ".sternly.json").is_file() else {}
check("init: the options give the files, the mode, the level, and the glossary", code == 0 and cfg == {
    "terms": ["docs/ste-terms.tsv"], "glossary": ["CONTEXT.md"], "level": "lite",
    "files": [{"paths": ["docs/**/*.md", "*.md"], "mode": "block"}],
    "records": {"limits": {"pr-body": 300, "issue-body": 400, "comment": 120}}}, f"{code} {cfg}\n{out}")
terms = (OPTS / "docs/ste-terms.tsv").read_text() if (OPTS / "docs/ste-terms.tsv").is_file() else ""
check("init: a term of the glossary of --glossary is not a candidate", "Ledger" not in terms and "Kubernetes" in terms, terms)
code2, out2 = sternly(OPTS, "lint", "docs/guide.md", "--brief")
check("init: the hook and the linter can read the config that the options give", code2 in (0, 1)
      and "not correct" not in out2, out2)

NOFILES = fresh("nofiles")
code, out = sternly(NOFILES, "init", "--no-files", "--level", "standard")
cfg = json.loads((NOFILES / ".sternly.json").read_text())
check("init --no-files: no files key and no level key for standard", code == 0 and "files" not in cfg
      and "level" not in cfg and "The hook checks no Markdown file" in out, f"{cfg}\n{out}")

GEX = fresh("gex", {"CONTEXT.md": "**Ledger**: a test.\n\nThis is **Kubernetes** text.\n"})
code, out = sternly(GEX, "init", "--glossary", "CONTEXT.md", "--glossary-exclude", "Kubernetes")
cfg = json.loads((GEX / ".sternly.json").read_text()) if (GEX / ".sternly.json").is_file() else {}
terms = (GEX / "docs/ste-terms.tsv").read_text() if (GEX / "docs/ste-terms.tsv").is_file() else ""
check("init --glossary-exclude: the config has the text, and the text is a candidate", code == 0
      and cfg.get("glossary-exclude") == ["Kubernetes"] and "# Kubernetes\t" in terms and "Ledger" not in terms, f"{cfg}\n{terms}")
GEX2 = fresh("gex2")
code, out = sternly(GEX2, "init", "--no-glossary", "--glossary-exclude", "x")
check("init --glossary-exclude with no glossary: no glossary-exclude key", code == 0
      and "glossary-exclude" not in json.loads((GEX2 / ".sternly.json").read_text()), out)

NOGLOSS = fresh("nogloss", {"GLOSSARY.md": "**Ledger**: a test.\n"})
code, out = sternly(NOGLOSS, "init", "--no-glossary")
cfg = json.loads((NOGLOSS / ".sternly.json").read_text())
check("init --no-glossary: no glossary key when GLOSSARY.md is there, and its term is a candidate", code == 0
      and "glossary" not in cfg and "Ledger" in (NOGLOSS / "docs/ste-terms.tsv").read_text(), f"{cfg}\n{out}")

code, out = sternly(HAS_CONFIG, "init", "--files", "docs/*.md", "--level=strict")
check("init: options with a config that is there change nothing, and it says so", code == 0
      and (HAS_CONFIG / ".sternly.json").read_text() == "{}\n" and "--files, --level changed nothing" in out, out)

for args, needle in [(["--mode", "stop"], "invalid choice"), (["--level", "loose"], "invalid choice"),
                     (["--files", "a.md", "--no-files"], "not the two"), (["--glossary", "missing.md"], "is not there"),
                     (["--glossary", "README.md", "--no-glossary"], "not the two"),
                     (["--frobnicate"], "unrecognized arguments")]:
    BAD = fresh("bad" + str(total))
    code, out = sternly(BAD, "init", *args)
    check("init: an option that is not correct gives exit code 2 and writes nothing: " + " ".join(args),
          code == 2 and needle in out and not (BAD / ".sternly.json").exists(), out)

code, out = sternly(WORDS, "categories")
check("categories: the technical nouns and the technical verbs of the dictionary", code == 0
      and "TN rule 1.5 category <number>" in out and "  1     Names of test data" in out
      and "TV rule 1.12 category <number>" in out and "  1 a)  Verbs of test data" in out, out)
code, out = sternly(WORDS, "categories", env=NO_DICT)
check("categories: a missing dictionary gives exit code 2", code == 2 and all(m in out for m in MISSING), out)

code, out = sternly(FRESH / "docs", "init")
check("init: refuses a folder that is not the top level", code == 2 and "top level" in out, out)

code, out = sternly(tmp, "init")
check("init: refuses a folder that is not in a git repo", code == 2, out)

def name(i):
    return "Zork" + chr(97 + i // 26) + chr(97 + i % 26)


MANY = make_repo("many", {"docs/many.md": "".join(f"The {name(i)} test.\n\n" * (80 - i) for i in range(70))})
sternly(MANY, "init")
rows = [l for l in (MANY / "docs/ste-terms.tsv").read_text().splitlines() if "category ?" in l]
check("init: 60 candidates at most", len(rows) == 60 and rows[0].startswith(f"# {name(0)}\t")
      and rows[-1].startswith(f"# {name(59)}\t"), rows[:2] + rows[-2:])


# ---------- sternly build-dictionary, in a Python that has no pymupdf ----------

BD = tmp / "build"
FAKE = BD / "fake"
FAKE.mkdir(parents=True)
# A pymupdf.py on PYTHONPATH hides a real pymupdf. In the run that build-dictionary starts again, it is a
# fake pymupdf: open() tells which Python runs it.
(FAKE / "pymupdf.py").write_text(
    "import os\nimport sys\n\n"
    "if not os.environ.get('STERNLY_PYMUPDF_RUN'):\n"
    "    raise ImportError(\"No module named 'pymupdf'\")\n\n\n"
    "def open(path):\n"
    "    sys.exit(f'fake pymupdf in {sys.prefix}: {path}')\n")
NO_PYMUPDF = BD / "nopymupdf"
NO_PYMUPDF.mkdir()
(NO_PYMUPDF / "pymupdf.py").write_text("raise ImportError(\"No module named 'pymupdf'\")\n")
NO_VENV = BD / "novenv"
NO_VENV.mkdir()
(NO_VENV / "venv.py").write_text("import sys\nsys.exit(\"No module named 'venv'\")\n")
WHEELS = BD / "wheels"
WHEELS.mkdir()
with zipfile.ZipFile(str(WHEELS / "pymupdf-0.0.1-py3-none-any.whl"), "w") as z:
    info = "pymupdf-0.0.1.dist-info/"
    z.writestr(info + "METADATA", "Metadata-Version: 2.1\nName: pymupdf\nVersion: 0.0.1\n")
    z.writestr(info + "WHEEL", "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
    z.writestr(info + "RECORD", f"{info}METADATA,,\n{info}WHEEL,,\n{info}RECORD,,\n")
PDF = BD / "standard.pdf"
PDF.write_text("not a PDF\n")
OUT = BD / "out.json"
SCRIPT = ROOT / "sternly" / "build_dictionary.py"


def fake_uv(code):
    """A folder for PATH with a fake uv. It writes STERNLY_PYMUPDF_RUN and its arguments to a log, and
    gives this exit code."""
    d = pathlib.Path(tempfile.mkdtemp(dir=str(BD)))
    (d / "uv").write_text(f'#!/bin/sh\necho "$STERNLY_PYMUPDF_RUN|$*" >> "{d}/log"\nexit {code}\n')
    (d / "uv").chmod(0o755)
    return d


def uv_calls(d):
    return (d / "log").read_text().splitlines() if (d / "log").is_file() else []


def build(path, pdf=PDF, **env):
    """sternly build-dictionary with only `path` on PATH and pip with no network. (code, output, the
    files that the run left in its temporary folder)."""
    temp = pathlib.Path(tempfile.mkdtemp(dir=str(BD)))
    env = dict(ENV, PATH=str(path), TMPDIR=str(temp), PIP_NO_INDEX="1", **env)
    env.setdefault("PYTHONPATH", str(FAKE))
    code, out = sternly(BD, "build-dictionary", str(pdf), "--out", str(OUT), env=env)
    return code, out, sorted(p.name for p in temp.iterdir())


UV = fake_uv(0)
code, out, left = build(UV)
# --python: uv must not use the Python that a .python-version file of the current folder names.
UV_RUN = f"run --no-project --python {sys.executable} --with pymupdf python"
check("build-dictionary: with no pymupdf, uv gets it for the Python that runs sternly, then runs the script again "
      "with it", code == 0 and "uv gets it for this one run" in out and uv_calls(UV) == [
          f"|{UV_RUN} -c import pymupdf",
          f"1|{UV_RUN} -W ignore {SCRIPT} {PDF} --out {OUT}"], f"{uv_calls(UV)}\n{out}")

UV_FAILS = fake_uv(1)
code, out, left = build(UV_FAILS)
check("build-dictionary: when uv cannot get pymupdf, it tells the cause and what to do", code == 1
      and "uv did not get pymupdf" in out and "network" in out and len(uv_calls(UV_FAILS)) == 1, out)

UV2 = fake_uv(0)
code, out, left = build(UV2, STERNLY_PYMUPDF_RUN="1", PYTHONPATH=str(NO_PYMUPDF))
check("build-dictionary: the run that it starts again does not start it again", code == 1
      and "has no pymupdf. Install pymupdf in a virtual environment" in out and uv_calls(UV2) == [], out)

UV3 = fake_uv(0)
code, out, left = build(UV3, pdf=BD / "missing.pdf")
check("build-dictionary: it examines the arguments before it gets pymupdf", code == 1
      and "missing.pdf: not found" in out and uv_calls(UV3) == [], out)

NO_UV = pathlib.Path(tempfile.mkdtemp(dir=str(BD)))
code, out, left = build(NO_UV, PIP_FIND_LINKS=str(WHEELS))
check("build-dictionary: with no uv, a virtual environment in a temporary folder gets pymupdf, and the "
      "folder goes away after the run", "A virtual environment in a temporary folder gets it" in out
      and "fake pymupdf in " in out and "sternly-pymupdf-" in out and f": {PDF}" in out and left == [],
      f"{left}\n{out}")

code, out, left = build(NO_UV)
check("build-dictionary: when pip cannot get pymupdf, it tells the cause and what to do", code == 1
      and "pip did not get pymupdf" in out and "network" in out and left == [], f"{left}\n{out}")

code, out, left = build(NO_UV, PYTHONPATH=f"{FAKE}{os.pathsep}{NO_VENV}")
check("build-dictionary: when Python cannot make a virtual environment, it tells the cause and what to do",
      code == 1 and "did not make a virtual environment" in out and "Install uv" in out and left == [],
      f"{left}\n{out}")

# A timeout of the Bash tool of Claude Code sends SIGTERM. The signal comes while Python makes the virtual environment.
TERM_TMP = pathlib.Path(tempfile.mkdtemp(dir=str(BD)))
p = subprocess.Popen([sys.executable, str(SCRIPT), str(PDF), "--out", str(OUT)], cwd=str(BD),
                     env=dict(ENV, PATH=str(NO_UV), TMPDIR=str(TERM_TMP), PIP_NO_INDEX="1", PYTHONPATH=str(FAKE)),
                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
for _ in range(300):
    if p.poll() is not None or list(TERM_TMP.iterdir()):
        break
    time.sleep(0.1)
found = [f.name for f in TERM_TMP.iterdir()]
p.send_signal(signal.SIGTERM)
out = p.communicate()[0]
time.sleep(1)       # a process that the signal did not stop can write to the folder again
left = sorted(f.name for f in TERM_TMP.iterdir())
check("build-dictionary: SIGTERM stops the run, and the temporary folder goes away", p.returncode == 143
      and len(found) == 1 and found[0].startswith("sternly-pymupdf-") and left == [], f"{p.returncode} {found} {left}\n{out}")

shutil.rmtree(tmp)
print(f"\n{total - failed} of {total} tests passed")
sys.exit(1 if failed else 0)
