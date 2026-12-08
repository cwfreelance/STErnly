"""Run the linter on the dictionary's own examples (column 3: STE, column 4: non-STE), to see how
well the linter agrees with the standard. It needs your dictionary.json (see paths.py).
Usage: python3 validate_examples.py [--show N] [--show-missed]"""
import collections, json, pathlib, sys, tempfile
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ste_lint as L

data = json.loads(L.DICT_PATH.read_text())
lex = L.Lexicon(data)
claims = L.Claims()
linter = L.Linter(lex, claims)

def examples(col):
    seen = set()
    for e in data["entries"]:
        for r in e["sub_rows"]:
            x = r[col]
            if x and x not in seen:
                seen.add(x)
                yield e, x

def run(texts):
    # one example per paragraph; the examples are in upper case in column 3: use sentence case
    out = []
    with tempfile.TemporaryDirectory() as d:
        p = pathlib.Path(d) / "ex.md"
        p.write_text("\n\n".join(t for _, t in texts) + "\n")
        rep = linter.lint_file(p)
    by_line = collections.defaultdict(list)
    for f in rep["findings"]:
        by_line[f["line"]].append(f)
    for k, (e, t) in enumerate(texts):
        out.append((e, t, by_line.get(2 * k + 1, [])))
    return out

def sentence_case(t):
    # Column 3 is printed in capitals. Lower-case it, but keep words that are in capitals in
    # the non-STE example of the same row would be better; we keep tokens with digits and
    # known abbreviations (2-4 letters not in the dictionary) in capitals.
    import re
    def fix(m):
        w = m.group(0)
        lw = w.lower()
        if lex.candidates(lw) or lw in L.SPELLED_NUMBERS:
            return lw
        return w if len(w) <= 5 else lw
    s = re.sub(r"[A-Z][A-Z'’-]*[A-Z]|[A-Z]", fix, t)
    return re.sub(r"(^|[.!?:]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), s)

show = int(sys.argv[sys.argv.index("--show") + 1]) if "--show" in sys.argv else 0
ste = [(e, sentence_case(t)) for e, t in examples("ste")]
res = run(ste)
fail = [(e, t, fs) for e, t, fs in res if any(f["severity"] == "error" for f in fs)]
print(f"STE examples: {len(res)}; with no error: {len(res) - len(fail)} ({100 * (len(res) - len(fail)) / len(res):.1f}%)")
c = collections.Counter(f["type"] for e, t, fs in fail for f in fs if f["severity"] == "error")
print("error types in failing STE examples:", dict(c.most_common()))
w = collections.Counter(f.get("word", "") .lower() for e, t, fs in fail for f in fs if f["severity"] == "error" and f["type"] in ("not-approved", "unlisted-form", "ing-form"))
print("most frequent words in those errors:", w.most_common(40))
for e, t, fs in fail[:show]:
    print("--", e["headword"], "|", t)
    for f in fs:
        if f["severity"] == "error":
            print("     ", f["rule"], f["type"], f.get("word"), "|", f["message"][:150])
non = list(examples("non_ste"))
res2 = run(non)
flag = [(e, t, fs) for e, t, fs in res2 if any(f["severity"] == "error" for f in fs)]
flag_any = [(e, t, fs) for e, t, fs in res2 if fs]
print(f"non-STE examples: {len(res2)}; with an error: {len(flag)} ({100 * len(flag) / len(res2):.1f}%); with any finding: {len(flag_any)} ({100 * len(flag_any) / len(res2):.1f}%)")
# does the finding name the headword of the entry?
hit = 0
for e, t, fs in res2:
    hw = e["headword"].split(" (")[0].lower()
    if any(hw in (f.get("word") or "").lower() or hw in f["message"].lower() for f in fs):
        hit += 1
print(f"non-STE examples where a finding names the entry's word: {hit} ({100 * hit / len(res2):.1f}%)")
if "--show-missed" in sys.argv:
    for e, t, fs in res2:
        if not fs:
            print("MISSED", e["headword"], "|", t)
