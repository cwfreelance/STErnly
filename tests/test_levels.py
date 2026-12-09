#!/usr/bin/env python3
"""Tests for the rule levels (--level and --rule) of ste_lint.py. Run: python3 tests/test_levels.py

The tests use the small dictionary of fixture.py (not the dictionary of the standard) and files in
a temporary folder.
"""
import ast
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "sternly"))
import fixture  # noqa: E402
import rule_keys  # noqa: E402
import ste_lint  # noqa: E402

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
kept = ste_lint.apply_levels([{"type": "not-approved-tn-example", "rule": "1.12", "severity": "check"}], [("1.1", "off")])
report(len(kept) == 1, "--rule: a part of a rule number does not apply (1.1 does not apply to 1.12)", str(kept))
code, d, _ = lint_json(ALL, "--rule", "9.9=off")
report(code == 1 and severities(d) == severities(std), "--rule: a rule number that no finding has changes nothing", str(severities(d)))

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

# 11. A KEY that is not a type of finding and does not have the form of a rule number: exit 2. The
# message names the KEY, gives the nearest known key, and gives the types of finding. A section
# number alone (3) is not a rule number: no finding has it.
NEAR = "The nearest known key is"
for spec, needles in [("contractions=off", ['"contractions" is not a type of finding', f'{NEAR} "contraction"']),
                      ("3=off", ['"3" is not a type of finding or a rule number']),
                      ("1=off", ['"1" is not']),
                      ("gr-7=check", [f'{NEAR} "GR-7"']),
                      ("frobnicate=off", ['"frobnicate" is not'])]:
    code, out, err = lint(ALL, "--rule", "6.3=check", "--rule", spec)
    report(code == 2 and out == "" and f"--rule {spec}: " in err and all(n in err for n in needles)
           and "The types of finding: conjunction-that, contraction," in err and "vertical-list" in err
           and (NEAR in err) == (spec in ("contractions=off", "gr-7=check")),
           f"bad input: --rule {spec} names the key and gives the types", f"(exit {code}) {err[-400:]!r}")


# 12. The list of the types of finding is the same as the types that ste_lint.py gives: the test reads
# the source. A type comes from "type": "..." in a dict, or from the argument ftype of Linter.add.
def texts(node):
    """The texts that an expression can give: a text, a sum of texts, or an if-expression."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.BinOp):
        return texts(node.left) + texts(node.right)
    if isinstance(node, ast.IfExp):
        return texts(node.body) + texts(node.orelse)
    return []


linter = next(n for n in ast.parse(pathlib.Path(LINT).read_text()).body
              if isinstance(n, ast.ClassDef) and n.name == "Linter")
types, rules, unread = set(), set(), []
for node in ast.walk(linter):
    if isinstance(node, ast.Dict):
        pairs = [(k.value, v) for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant)]
    elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "add"
          and isinstance(node.func.value, ast.Name) and node.func.value.id == "self"):
        pairs = list(zip(("line", "severity", "rule", "type"), node.args))     # add(line, severity, rule, ftype, ...)
        pairs += [("type" if k.arg == "ftype" else k.arg, k.value) for k in node.keywords]
    else:
        continue
    for key, value in pairs:
        if key == "type":
            types.update(texts(value))
            # a type that is not a text comes from a dict of a finding, for example r["type"]
            if not texts(value) and not (isinstance(value, ast.Subscript) and texts(value.slice) == ["type"]):
                unread.append(ast.unparse(value))
        elif key == "rule":
            rules.update(r.strip() for t in texts(value) for r in t.split(",") if r.strip())
listed = set(rule_keys.FINDING_TYPES)
report(types == listed and not unread, "keys: FINDING_TYPES has each type that ste_lint.py gives, and no other",
       f"not in the list: {sorted(types - listed)}; not in ste_lint.py: {sorted(listed - types)}; not read: {unread}")
report(len(rules) > 20 and all(rule_keys.is_known_key(r) for r in rules),
       "keys: each rule number of ste_lint.py has the form of a rule number",
       f"{len(rules)} {sorted(r for r in rules if not rule_keys.is_known_key(r))}")
report(list(rule_keys.FINDING_TYPES) == sorted(listed), "keys: FINDING_TYPES is in alphabetical order")

# 13. The function that tells if a key is known, and the keys of the presets.
known = ["contraction", "vertical-list", "6.3", "1.12", "GR-7", "9.9"]
unknown = ["contractions", "3", "1", "gr-7", "GR7", "GR-", "6.", ".3", "3.4.1", " 6.3", "6.3, 8.6", ""]
report(all(rule_keys.is_known_key(k) for k in known) and not any(rule_keys.is_known_key(k) for k in unknown),
       "keys: is_known_key accepts a type and the form of a rule number, and nothing else",
       f"{[k for k in known if not rule_keys.is_known_key(k)]} {[k for k in unknown if rule_keys.is_known_key(k)]}")
preset_keys = [k for p in ste_lint.PRESETS.values() for k in p] + list(ste_lint.WORD_ERROR_TYPES)
report(preset_keys and all(rule_keys.is_known_key(k) for k in preset_keys),
       "keys: PRESETS and WORD_ERROR_TYPES use only known keys", str([k for k in preset_keys if not rule_keys.is_known_key(k)]))

shutil.rmtree(tmp, ignore_errors=True)
print(f"\n{total} cases, {failed} failed")
sys.exit(1 if failed else 0)
