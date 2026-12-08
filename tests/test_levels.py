#!/usr/bin/env python3
"""Tests for the rule levels (--level and --rule) of ste_lint.py. Run: python3 tests/test_levels.py

The tests use the small dictionary of fixture.py (not the dictionary of the standard) and files in
a temporary folder.
"""
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import fixture  # noqa: E402

LINT = str(ROOT / "sternly" / "ste_lint.py")
tmp = pathlib.Path(tempfile.mkdtemp(prefix="sternly-levels-")).resolve()
DICT = tmp / "dictionary.json"
fixture.write_dictionary(DICT)

LONG = " ".join(["test"] * 30) + " reads it."
# One finding of each type that the linter can give as an error, and two checks.
ALL = tmp / "all.md"
ALL.write_text(
    "# Showing the test\n\n"
    "The test is showing the result. It's a good test.\n"
    "The user has showed the result; the test is good.\n"
    "The colour of the line is good. He reads the test.\n"
    "The result is shorter. The Acme test reads the endpoint.\n"
    "The test must be read before the end. The test now shows it.\n\n"
    + LONG + "\n\n"
    "- the test\n"
    "- The end,\n")
WORDS = tmp / "words.md"          # only errors that a word choice causes
WORDS.write_text("The test now shows the colour.\n")
OLD = tmp / "old.md"
OLD.write_text("The test now shows the result.\n")
NEW = tmp / "new.md"              # adds a word that is not in the dictionary, and keeps "now"
NEW.write_text("The test now shows the result.\n\nThe test shows the endpoint.\n")
NEW_NOW = tmp / "new-now.md"      # adds a second "now"
NEW_NOW.write_text("The test now shows the result.\n\nThe user now reads the test.\n")

failed = total = 0


def report(ok, name, detail=""):
    global failed, total
    total += 1
    failed += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f"\n      {detail}"))


def lint(*args, prelude=None):
    cmd = [sys.executable, LINT] if prelude is None else [sys.executable, "-c", prelude, LINT]
    p = subprocess.run(cmd + [str(a) for a in args] + ["--dictionary", str(DICT)],
                       capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


def lint_json(*args):
    code, out, err = lint(*args, "--json")
    return code, (json.loads(out) if out.strip() else None), err


def severities(data):
    """Type -> sorted list of the severities of its findings."""
    out = {}
    for f in data["files"][0]["findings"]:
        out.setdefault(f["type"], []).append(f["severity"])
    return {k: sorted(v) for k, v in out.items()}


STRUCTURE = ["sentence-length", "paragraph-length", "perfect-tense", "progressive", "modal-passive",
             "contraction", "semicolon", "vertical-list"]
WORD = ["not-approved", "ing-form", "unlisted-form", "spelling", "gender-word"]

# 1. With no flag, the level step does not run, thus the output is that of the linter before the
# levels. The prelude makes the level step fail if it runs. --level standard gives the same bytes.
NO_STEP = ("import os, sys; sys.argv = sys.argv[1:]; sys.path.insert(0, os.path.dirname(sys.argv[0]))\n"
           "import ste_lint\n"
           "def fail(*a):\n    raise SystemExit('the level step ran')\n"
           "ste_lint.apply_levels = fail\nsys.exit(ste_lint.main(sys.argv[1:]))")
for f, extra in [(ALL, []), (ALL, ["--json"]), (ALL, ["--brief"]), (NEW, []), (NEW, ["--json"]),
                 (NEW, ["--base", str(OLD)]), (NEW, ["--json", "--base", str(OLD)])]:
    base = lint(f, *extra, prelude=NO_STEP)
    plain = lint(f, *extra)
    std = lint(f, *extra, "--level", "standard")
    name = " ".join([f.name] + extra).replace(str(tmp) + "/", "")
    report(base == plain and plain == std and base[2] == "",
           f"no flag: the output is the same as before, and as --level standard ({name})",
           f"{base[0]} {plain[0]} {std[0]} {base[2]!r}")

# 2. standard: the severities of today.
code, std, _ = lint_json(ALL)
sev = severities(std)
report(code == 1 and all("error" in sev.get(t, []) for t in STRUCTURE + WORD),
       "standard: each type of error is an error", str(sev))
report(sev.get("not-in-dictionary") == ["check"] * len(sev.get("not-in-dictionary", []))
       and sev.get("probable-proper-noun") == ["check"], "standard: a word not in the dictionary is a check", str(sev))
report(sev.get("ing-form") == ["check", "error"], "standard: an -ing form in a heading is a check", str(sev))

# 3. lite: the word-choice errors are checks; structure and grammar stay errors.
code, lite, _ = lint_json(ALL, "--level", "lite")
sev = severities(lite)
report(all(set(sev[t]) == {"check"} for t in WORD), "lite: each word-choice error is a check", str(sev))
report(all(sev[t] == std_sev for t, std_sev in severities(std).items() if t in STRUCTURE),
       "lite: the structure and grammar findings do not change", str(sev))
report(lite["errors"] == std["errors"] - 5 and lite["checks"] == std["checks"] + 5 and code == 1,
       "lite: the counts use the final severities", f"{lite['errors']} {lite['checks']}")
code, out, _ = lint(WORDS, "--level", "lite", "--brief")
report(code == 0 and "TOTAL: 0 errors, 2 checks" in out, "lite: word-choice errors only, exit 0", out[-200:])
code, out, _ = lint(WORDS, "--brief")
report(code == 1 and "TOTAL: 2 errors" in out, "standard: the same file, exit 1", out[-200:])

# 4. strict: a word that is not in the dictionary and a probable proper noun are errors.
code, strict, _ = lint_json(ALL, "--level", "strict")
sev = severities(strict)
n_nid = len(sev["not-in-dictionary"])
report(set(sev["not-in-dictionary"]) == {"error"} and sev["probable-proper-noun"] == ["error"],
       "strict: not-in-dictionary and probable-proper-noun are errors", str(sev))
report(strict["errors"] == std["errors"] + n_nid + 1 and strict["checks"] == std["checks"] - n_nid - 1,
       "strict: the counts use the final severities", f"{strict['errors']} {strict['checks']}")
others = {t: v for t, v in severities(std).items() if t not in ("not-in-dictionary", "probable-proper-noun")}
report(all(sev[t] == v for t, v in others.items()), "strict: the other findings do not change", str(sev))
code, out, _ = lint(OLD, "--level", "strict", "--rule", "not-approved=check", "--brief")
report(code == 0, "strict: a file with no word outside the dictionary, exit 0", out[-200:])

# 5. --rule by type.
_, d, _ = lint_json(ALL, "--rule", "contraction=check")
report(severities(d)["contraction"] == ["check"] and d["errors"] == std["errors"] - 1,
       "--rule by type: contraction=check", str(severities(d)))
_, d, _ = lint_json(ALL, "--rule", "probable-proper-noun=error")
report(severities(d)["probable-proper-noun"] == ["error"], "--rule by type: a check becomes an error", str(severities(d)))

# 6. --rule by rule number: 3.4 is in "3.2, 3.4" (perfect-tense) and in "3.4, 3.6" (modal-passive).
_, d, _ = lint_json(ALL, "--rule", "3.4=check")
s = severities(d)
report(s["perfect-tense"] == ["check"] and s["modal-passive"] == ["check"] and s["progressive"] == ["error"],
       "--rule by rule number: 3.4=check", str(s))
_, d, _ = lint_json(ALL, "--rule", "GR-7=check")
report(severities(d)["gender-word"] == ["check"], "--rule by rule number: GR-7=check", str(severities(d)))
_, d, _ = lint_json(ALL, "--rule", "3=off", "--rule", "1=off")
report(severities(d) == severities(std), "--rule: a part of a rule number does not apply", str(severities(d)))

# 7. off removes the finding, from the findings, the counts, and the summary lists.
_, d, _ = lint_json(ALL, "--rule", "4.3=off", "--rule", "not-approved=off")
f = d["files"][0]
n_list = len(severities(std)["vertical-list"])
report("vertical-list" not in f["counts"] and "not-approved" not in f["counts"]
       and not any(x["type"] in ("vertical-list", "not-approved") for x in f["findings"]) and f["not_approved"] == [],
       "off: the findings go from the report", json.dumps(f["counts"]))
report(d["errors"] == std["errors"] - (n_list - 1) - 1 and d["checks"] == std["checks"] - 1,
       "off: the counts do not include them", f"{d['errors']} {d['checks']}")
code, out, _ = lint(WORDS, "--rule", "not-approved=off", "--rule", "spelling=off")
report(code == 0 and "TOTAL: 0 errors, 0 checks" in out and "“now”" not in out and "not-approved" not in out,
       "off: human output, exit 0", out[-300:])

# 8. The order: a --rule wins over the preset, and the last --rule that applies wins.
_, d, _ = lint_json(ALL, "--level", "lite", "--rule", "not-approved=error")
s = severities(d)
report(s["not-approved"] == ["error"] and s["spelling"] == ["check"], "order: --rule wins over --level lite", str(s))
_, d, _ = lint_json(ALL, "--rule", "not-approved=error", "--level", "lite")
report(severities(d)["not-approved"] == ["error"], "order: --rule wins also when --level comes after it", str(severities(d)))
_, d, _ = lint_json(ALL, "--level", "strict", "--rule", "1.5=check")
s = severities(d)
report(s["probable-proper-noun"] == ["check"] and set(s["not-in-dictionary"]) == {"check"},
       "order: --rule by rule number wins over --level strict", str(s))
_, d, _ = lint_json(ALL, "--rule", "3.4=off", "--rule", "modal-passive=error")
s = severities(d)
report(s.get("modal-passive") == ["error"] and "perfect-tense" not in s, "order: the last --rule wins (off, then error)", str(s))
_, d, _ = lint_json(ALL, "--rule", "modal-passive=error", "--rule", "3.4=off")
s = severities(d)
report("modal-passive" not in s and "perfect-tense" not in s, "order: the last --rule wins (error, then off)", str(s))

# 9. --base uses the final severities.
code, out, _ = lint(NEW, "--base", OLD, "--brief")
report(code == 0 and "TOTAL: 0 errors added (1 kept from the old file), 1 checks" in out,
       "base: standard, a new word outside the dictionary is a check", out[-200:])
code, out, _ = lint(NEW, "--base", OLD, "--level", "strict", "--brief")
report(code == 1 and "TOTAL: 1 errors added (1 kept from the old file), 0 checks" in out
       and "endpoint" in out, "base: strict, the new word is an added error", out[-200:])
code, out, _ = lint(NEW_NOW, "--base", OLD, "--brief")
report(code == 1 and "1 errors added (1 kept" in out, "base: standard, a second “now” is added", out[-200:])
code, out, _ = lint(NEW_NOW, "--base", OLD, "--level", "lite", "--brief")
report(code == 0 and "0 errors added (0 kept from the old file), 2 checks" in out,
       "base: lite, the word errors are checks", out[-200:])
code, d, _ = lint_json(NEW_NOW, "--base", OLD, "--rule", "1.1=off")
report(code == 0 and d["errors"] == 0 and d["checks"] == 0 and d["files"][0]["kept"] == 0,
       "base: off, no error to compare", json.dumps({k: d["files"][0][k] for k in ("added", "kept")}))

# 10. Bad input: exit 2.
for args, needle in [(["--rule", "contraction=warn"], "LEVEL must be one of"),
                     (["--rule", "contraction"], "KEY=LEVEL"),
                     (["--rule", "=off"], "KEY=LEVEL"),
                     (["--rule", "contraction=OFF"], "LEVEL must be one of"),
                     (["--level", "loose"], "invalid choice"),
                     (["--level"], "expected one argument")]:
    code, out, err = lint(ALL, *args)
    report(code == 2 and needle in err and out == "", "bad input: " + " ".join(args), f"(exit {code}) {err[-200:]!r}")

shutil.rmtree(tmp, ignore_errors=True)
print(f"\n{total} cases, {failed} failed")
sys.exit(1 if failed else 0)
