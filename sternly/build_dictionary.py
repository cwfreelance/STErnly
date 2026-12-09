"""Parse the ASD-STE100 Issue 9 dictionary (PDF pages 149-434) into dictionary.json.

Local use only. The output holds text of a copyrighted standard: do not commit it and do not give
it to other persons. It goes into a folder of your user account (see paths.py).

How the parse works
- Each dictionary page is a four-column table. The column starts come from the table header
  words ("Word", "Approved meaning/", "STE EXAMPLE", "Non-STE example") on that page, because
  odd and even pages have different margins.
- Words are rebuilt from the characters (rawdict), so a span that runs across a column border
  is split correctly.
- The table rules (thin horizontal lines) split the table into rows. A rule that covers column 1
  ends an entry. A rule that covers only columns 3-4 (or 2-4) ends a sub-row (one alternative,
  one meaning, or one more example).
- A new entry starts at a row whose column 1 holds bold text. A page that starts with an empty
  column 1 continues the entry from the page before.
- The "help" text is found from the help symbol (a drawn square): the lines to its right, from
  its top down while they keep the same left edge. Help text is kept apart from the meaning.

Run: python3 build_dictionary.py PDF [--out PATH] [--page N]
PDF is your copy of ASD-STE100 Issue 9. --page prints the parsed entries of one page for a spot
check and does not write the file.

This script needs pymupdf; the linter does not. When Python cannot import pymupdf, the script gets
it for this one run and installs nothing in your Python. It runs again with uv when uv is on the
PATH, else in a virtual environment in a temporary folder that it removes after the run. It prints
one line that tells which way it uses.
"""
import argparse
import json
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from paths import DICT_PATH  # noqa: E402
FIRST, LAST = 149, 434
AGAIN = "STERNLY_PYMUPDF_RUN"  # set in the run that run_with_pymupdf starts: that run starts no more runs
NETWORK = "Make sure that this computer can connect to the network (pypi.org), then do the command again."
POS_ALL = ("n", "v", "adj", "adv", "pron", "art", "prep", "conj", "TN", "TV")
POS_RE = re.compile(r"\((n|v|adj|adv|pron|art|prep|conj|TN|TV)\)")


def page_words(page):
    """Words with position and bold flag, rebuilt from characters."""
    words = []
    raw = page.get_text("rawdict")
    for block in raw["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                bold = "Bold" in span["font"]
                italic = "Italic" in span["font"]
                cur = None
                last_x1 = None
                for ch in span["chars"]:
                    c = ch["c"]
                    x0, y0, x1, y1 = ch["bbox"]
                    if c.isspace() or (cur is not None and last_x1 is not None and x0 - last_x1 > 2.5):
                        if cur is not None:
                            words.append(cur)
                            cur = None
                        if c.isspace():
                            last_x1 = x1
                            continue
                    if cur is None:
                        cur = {"t": "", "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                               "bold": bold, "italic": italic, "size": span["size"]}
                    cur["t"] += c
                    cur["x1"] = x1
                    cur["y1"] = max(cur["y1"], y1)
                    last_x1 = x1
                if cur is not None:
                    words.append(cur)
    return words


def page_layout(page, words):
    hdr = {}
    for w in words:
        if w["y0"] < 85 and w["bold"]:
            if w["t"] == "Word":
                hdr["c1"] = w["x0"]
            elif w["t"] == "Approved":
                hdr["c2"] = w["x0"]
            elif w["t"] == "STE" and "c3" not in hdr:
                hdr["c3"] = w["x0"]
            elif w["t"] == "Non-STE":
                hdr["c4"] = w["x0"]
            if w["t"] in ("Word", "Approved", "STE", "Non-STE"):
                hdr["y"] = max(hdr.get("y", 0), w["y1"])
    if len(hdr) < 5:
        raise SystemExit(f"page {page.number + 1}: table header not found: {hdr}")
    return hdr


def page_rules(page, lay):
    """Horizontal table rules, merged per y. Returns list of (y, x0, x1)."""
    segs = []
    for dr in page.get_drawings():
        r = dr["rect"]
        if r.height < 2 and r.width > 0.3 and dr.get("fill") is not None:
            segs.append((round((r.y0 + r.y1) / 2, 1), r.x0, r.x1))
        elif dr.get("color") is not None and r.height < 2 and r.width > 0.3:
            segs.append((round((r.y0 + r.y1) / 2, 1), r.x0, r.x1))
    segs.sort()
    merged = []
    for y, x0, x1 in segs:
        if merged and abs(merged[-1][0] - y) < 0.8 and x0 <= merged[-1][2] + 2:
            m = merged[-1]
            merged[-1] = (m[0], min(m[1], x0), max(m[2], x1))
        elif merged and abs(merged[-1][0] - y) < 0.8:
            # same y, gap: keep the widest coverage that is contiguous later
            merged.append((y, x0, x1))
        else:
            merged.append((y, x0, x1))
    out = []
    for y, x0, x1 in merged:
        if y <= lay["y"] + 6 or y > 718:
            continue  # header rule or below the body
        covers_c34 = x0 < lay["c3"] and x1 > lay["c4"] + 40
        if not covers_c34:
            continue
        out.append({"y": y, "entry": x0 < lay["c2"] - 30})
    return out


def col_of(x, lay):
    # Content starts up to 10 pt left of its header word (pages 205, 206); a short word at the
    # end of the column to the left can start 13 pt left of the next header. Split at 11.5.
    if x < lay["c2"] - 11.5:
        return 1
    if x < lay["c3"] - 11.5:
        return 2
    if x < lay["c4"] - 11.5:
        return 3
    return 4


def group_lines(ws):
    """Group words of one column into lines (by y), each line a list of words."""
    ws = sorted(ws, key=lambda w: (round(w["y0"]), w["x0"]))
    lines = []
    for w in ws:
        if lines and abs(lines[-1][0]["y0"] - w["y0"]) < 3:
            lines[-1].append(w)
        else:
            lines.append([w])
    for ln in lines:
        ln.sort(key=lambda w: w["x0"])
    return lines


def help_icons(page):
    """The help symbol: a 23 x 23 pt dark-blue square with a yellow sign in it."""
    icons = []
    for dr in page.get_drawings():
        f = dr.get("fill")
        r = dr["rect"]
        if f and 20 < r.width < 26 and 20 < r.height < 26 and f[2] > 0.3 and f[0] < 0.1:
            if not any(abs(r.x0 - i.x0) < 1 and abs(r.y0 - i.y0) < 1 for i in icons):
                icons.append(r)
    return icons


def mark_help(body, icons, lay, rule_ys):
    """Mark the words of each help text. The text starts at the right of the help symbol, level
    with it, and keeps that left edge while it is beside the symbol. Below the symbol the text
    can wrap back to the left edge of the column. The block ends at a gap of more than one line,
    at a table rule, or at a line in upper case (an alternative)."""
    for icon in icons:
        col = col_of(icon.x0 + 1, lay)
        ws = [w for w in body if col_of(w["x0"], lay) == col]
        lines = group_lines(ws)
        first = [ln for ln in lines if ln[0]["x0"] >= icon.x1 + 1 and -9 <= ln[0]["y0"] - icon.y0 <= 12]
        if not first:
            continue
        block_x = first[0][0]["x0"]
        prev_y = None
        for ln in lines:
            y = ln[0]["y0"]
            if y < first[0][0]["y0"] - 0.5:
                continue
            if prev_y is not None:
                # a rule is drawn about 1.5 pt below the top of the first text line of its row,
                # so compare rules with the middle of the lines
                mid, prev_mid = y + 5, prev_y + 5
                if y - prev_y > 13.5 or any(prev_mid < r < mid for r in rule_ys):
                    break
            beside = y < icon.y1 - 2
            txt = " ".join(w["t"] for w in ln)
            if beside:
                if ln[0]["x0"] < block_x - 1.5:
                    # text in the same column but left of the symbol: not part of this help
                    ln = [w for w in ln if w["x0"] >= block_x - 1.5]
                    if not ln:
                        break
            elif ln[0]["x0"] < block_x - 1.5 and is_upper_text(txt):
                break
            for w in ln:
                w["help"] = True
            prev_y = y


def parse_page(pn, page):
    words = page_words(page)
    lay = page_layout(page, words)
    body = [w for w in words if w["y0"] > lay["y"] + 2 and w["y1"] < 722]
    if " ".join(w["t"] for w in body) == "Blank Page":
        return []
    rules = page_rules(page, lay)
    mark_help(body, help_icons(page), lay, [r["y"] for r in rules])
    bounds = [r["y"] for r in rules]
    rows = []
    edges = [lay["y"]] + bounds + [10_000]
    for i in range(len(edges) - 1):
        top, bot = edges[i], edges[i + 1]
        cell = {1: [], 2: [], 3: [], 4: []}
        for w in body:
            mid = (w["y0"] + w["y1"]) / 2
            if top < mid <= bot:
                cell[col_of(w["x0"], lay)].append(w)
        if not any(cell.values()):
            continue
        row = {"page": pn, "y": round(top, 1),
               "entry_rule_above": (i == 0) or rules[i - 1]["entry"],
               "head": [], "c1help": [], "c2": [], "c2help": [], "c3": [], "c4": [], "odd": []}
        c1 = cell[1]
        for ln in group_lines([w for w in c1 if not w.get("help")]):
            if all(w["bold"] for w in ln):
                row["head"].append(" ".join(w["t"] for w in ln))
            else:
                row["odd"].append("c1:" + " ".join(w["t"] for w in ln))
        row["c1help"] = [" ".join(w["t"] for w in ln) for ln in group_lines([w for w in c1 if w.get("help")])]
        row["c2"] = [" ".join(w["t"] for w in ln) for ln in group_lines([w for w in cell[2] if not w.get("help")])]
        row["c2help"] = [" ".join(w["t"] for w in ln) for ln in group_lines([w for w in cell[2] if w.get("help")])]
        for c in (3, 4):
            odd = [w for w in cell[c] if w.get("help")]
            if odd:
                row["odd"].append(f"c{c} help:" + " ".join(w["t"] for w in odd))
            row[f"c{c}"] = [" ".join(w["t"] for w in ln) for ln in group_lines(cell[c])]
        rows.append(row)
    return rows


def norm_space(s):
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"(\w)- (\w)", r"\1-\2", s)  # keep line-end hyphens of words like THREE-VIEW
    return s


def join_lines(lines):
    """Join wrapped lines of one cell. A line that ends with '-' joins without a space only
    when the next line starts with a lowercase letter (a real word break is rare in this PDF;
    hyphenated compounds keep their hyphen)."""
    out = ""
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        if not out:
            out = ln
        elif out.endswith("-"):
            out += ln
        else:
            out += " " + ln
    return re.sub(r"\s+", " ", out).strip()


def parse_head(lines):
    """Split column-1 bold text into headword, part(s) of speech, and listed forms."""
    text = join_lines(lines)
    m = POS_RE.search(text)
    if not m:
        return {"headword": text, "pos": None, "forms": [], "head_raw": text, "problem": "no part of speech"}
    headword = text[: m.start()].strip()
    rest = text[m.end():].strip()
    pos = [m.group(1)]
    # further parts of speech right after, for example "(adj), (adv)" -- keep if present
    while True:
        m2 = re.match(r",?\s*\((n|v|adj|adv|pron|art|prep|conj)\)", rest)
        if not m2:
            break
        pos.append(m2.group(1))
        rest = rest[m2.end():].strip()
    rest = rest.lstrip(",").strip()
    forms_also = []
    also = re.search(r"\(also ([^)]*)\)", rest)
    if also:
        forms_also = [f.strip() for f in also.group(1).split(",") if f.strip()]
        rest = (rest[: also.start()] + rest[also.end():]).strip()
    rest = rest.strip("() ")
    forms = [f.strip(" ,()") for f in rest.split(",") if f.strip(" ,()")]
    if " " not in headword:
        # a one-word verb has one-word forms; the PDF omits a comma in "OCCURS OCCURRED" and
        # "PROTRUDES PROTRUDED PROTRUDED"
        forms = [x for f in forms for x in f.split()]
    return {"headword": headword, "pos": pos, "forms": forms + forms_also, "head_raw": text}


ALT_RE = re.compile(r"((?:[A-Z0-9][A-Z0-9'’./-]*|…|\.\.\.)(?:\s+(?:[A-Z0-9][A-Z0-9'’./-]*|…|\.\.\.))*)\s*\((n|v|adj|adv|pron|art|prep|conj|TN|TV)\)")


def is_upper_text(s):
    letters = [c for c in s if c.isalpha()]
    return bool(letters) and all(c.isupper() for c in letters)


def parse_alternatives(c2text):
    """Words in a column-2 cell of a word that is not approved (or of an approved word's
    restricted-meaning rows). Returns (words, note): words is a list of {word, pos}, where a
    phrase without a part of speech has pos None; note is mixed-case text in the cell, if any.
    The cell text itself is kept as printed in the entry; this list is only a help for search."""
    words = []
    pos_end = 0
    for m in ALT_RE.finditer(c2text):
        between = c2text[pos_end:m.start()].strip(" ,")
        if between and is_upper_text(between):
            words.append({"word": between, "pos": None})
        words.append({"word": m.group(1).strip(), "pos": m.group(2)})
        pos_end = m.end()
    tail = c2text[pos_end:].strip(" ,")
    note = None
    if tail:
        if is_upper_text(POS_RE.sub("", tail)):
            words.append({"word": tail, "pos": None})
        else:
            note = tail
    return words, note


def build_entries(rows):
    entries = []
    cur = None
    problems = []
    for row in rows:
        starts = bool(row["head"]) and (row["entry_rule_above"] or cur is None)
        if row["head"] and not starts:
            # bold column-1 text below a sub-row rule: either more forms or a new entry that the
            # PDF did not separate with a full rule. Decide by a part of speech in the text.
            if POS_RE.search(" ".join(row["head"])) and cur and cur["_head_lines"]:
                starts = True
                problems.append(f"p{row['page']}: entry without full rule: {row['head'][0]}")
        if starts:
            cur = {"_rows": [], "_head_lines": [], "page": row["page"], "page_end": row["page"]}
            entries.append(cur)
        elif cur is None:
            problems.append(f"p{row['page']}: text before the first entry: {row}")
            continue
        if not row["entry_rule_above"] and row["head"] and not starts:
            pass
        cur["_head_lines"].extend(row["head"])
        cur["_rows"].append(row)
        cur["page_end"] = row["page"]
    return entries, problems


def finish(entry):
    head = parse_head(entry["_head_lines"])
    rows = entry["_rows"]
    hw = head["headword"]
    # Upper case = approved (dictionary introduction, column 1). Judge the word itself, not a
    # note in parentheses such as "MATT (or MATTE)" or "case (in case of)".
    approved = is_upper_text(re.split(r"\s*\(", hw)[0])
    out = {
        "headword": hw,
        "key": hw.lower(),
        "pos": head["pos"][0] if head["pos"] else None,
        "pos_all": head["pos"] or [],
        "approved": approved,
        "forms": head["forms"],
        "forms_note": " ".join(join_lines(r["c1help"]) for r in rows if r["c1help"]) or None,
        "meaning": None,
        "meanings": [],
        "alternatives": [],
        "help": [],
        "ste_examples": [],
        "non_ste_examples": [],
        "sub_rows": [],
        "page": entry["page"],
        "page_end": entry["page_end"],
    }
    if head.get("problem"):
        out["problem"] = head["problem"]
    restricted = False  # True after help such as "For other meanings, use:"
    last_alt = None
    for r in rows:
        c2 = join_lines(r["c2"])
        c3 = join_lines(r["c3"])
        c4 = join_lines(r["c4"])
        hp = join_lines(r["c2help"])
        sub = {"page": r["page"], "y": r["y"], "c2": c2, "help": hp, "ste": c3, "non_ste": c4}
        if r["odd"]:
            sub["odd"] = r["odd"]
            out.setdefault("problem", "unplaced text")
        out["sub_rows"].append(sub)
        if hp:
            out["help"].append(hp)
            if re.search(r"use\s*:\s*$", hp):
                restricted = True
        if c3:
            out["ste_examples"].append(c3)
        if c4:
            out["non_ste_examples"].append(c4)
        if not c2:
            if last_alt is not None and (c3 or c4):
                last_alt["examples"].append({"ste": c3, "non_ste": c4})
            elif not approved and (c3 or c4):
                # a word that is not approved, with only help text ("Use a different
                # construction."): the example shows the construction
                last_alt = {"text": None, "words": [], "construction": hp or None,
                            "for_restricted_meaning": False,
                            "examples": [{"ste": c3, "non_ste": c4}]}
                out["alternatives"].append(last_alt)
            continue
        words, note = parse_alternatives(c2)
        if approved and (not restricted or not words):
            out["meanings"].append(c2)
            continue
        last_alt = {"text": c2, "words": words, "for_restricted_meaning": approved,
                    "examples": [{"ste": c3, "non_ste": c4}] if (c3 or c4) else []}
        if note:
            last_alt["note"] = note
        out["alternatives"].append(last_alt)
    out["meaning"] = " ".join(out["meanings"]) or None
    out["approved_example"] = out["ste_examples"][0] if out["ste_examples"] else None
    out["not_approved_example"] = out["non_ste_examples"][0] if out["non_ste_examples"] else None
    return out


HEADER_RE = re.compile(r"^(ASD-STE100 Simplified Technical English|Issue 9|Part 1 - Writing [Rr]ules|"
                       r"Page 1-\d+-\d+|2025-01-15)$")


def part1_lines(doc, first, last):
    out = []
    for pn in range(first, last + 1):
        for ln in doc[pn - 1].get_text().splitlines():
            t = ln.strip()
            if t and not HEADER_RE.match(t):
                out.append((pn, t))
    return out


def split_examples(text):
    """Split a comma list of example terms; drop notes in parentheses (abbreviations, symbols)."""
    items = []
    for raw in re.split(r",\s*", text):
        t = re.sub(r"\([^)]*\)", "", raw).strip(" .“”\"")
        t = re.sub(r"\s+", " ", t)
        if t:
            items.append(t)
    return items


def parse_categories(doc):
    """Technical noun categories (rule 1.5, PDF pages 49-53) and technical verb categories
    (rule 1.12, PDF pages 57-59), with the example terms the standard gives for each."""
    lines = part1_lines(doc, 49, 53)
    start = next(i for i, (_, t) in enumerate(lines) if t.startswith("more of these twenty-two categories"))
    end = next(i for i, (_, t) in enumerate(lines) if t.startswith("The technical nouns in their related"))
    nouns, cur, state = [], None, None
    for pn, t in lines[start + 1:end]:
        m = re.match(r"^(\d{1,2})\.\s*(.*)$", t)
        if m and int(m.group(1)) == len(nouns) + 1:
            cur = {"category": m.group(1), "title": m.group(2), "page": pn, "examples": []}
            nouns.append(cur)
            state = "title" if not m.group(2) else "desc"
            continue
        if state == "title":
            cur["title"] = t
            state = "desc"
        elif state == "desc":
            if t.endswith("."):
                state = "ex"
        elif state == "ex":
            items = split_examples(t)
            if items and all(len(i.split()) <= 6 for i in items):
                cur.setdefault("_raw", []).append(t)
            else:
                state = "note"  # the note under category 17 (colors)
    lines = part1_lines(doc, 57, 59)
    start = next(i for i, (_, t) in enumerate(lines) if t.startswith("more of these four categories"))
    end = next(i for i, (_, t) in enumerate(lines) if t.startswith("The technical verbs in their related"))
    verbs, cat, cur, state = [], None, None, None
    for pn, t in lines[start + 1:end]:
        m = re.match(r"^(\d)\.\s+(.*)$", t)
        if m:
            cat = {"category": m.group(1), "title": m.group(2)}
            cur = None
            state = "desc"
            continue
        m = re.match(r"^([a-f])\)\s*(.*)$", t)
        if m:
            cur = {"category": f"{cat['category']} {m.group(1)})",
                   "title": f"{cat['title']}: {m.group(2)}".rstrip(": "), "page": pn, "examples": []}
            verbs.append(cur)
            state = "subtitle" if (not m.group(2) or not m.group(2).endswith(":")) else "ex"
            if m.group(2) and not m.group(2).endswith(":"):
                state = "maybe_more_title"
            continue
        if state == "desc":
            if t.endswith(":") or t.endswith("."):
                state = "wait" if t.endswith(":") else "ex"
                if state == "ex":
                    cur = {"category": cat["category"], "title": cat["title"], "page": pn, "examples": []}
                    verbs.append(cur)
            continue
        if state == "subtitle":
            cur["title"] += ": " + t.rstrip(":") if not cur["title"].endswith(":") else t
            state = "ex"
            continue
        if state == "maybe_more_title" and t.endswith(":"):
            cur["title"] += " " + t.rstrip(":")
            state = "ex"
            continue
        if cur is not None:
            cur.setdefault("_raw", []).append(t)
            state = "ex"
    # An example term can wrap onto the next line ("hazard / lights"): join the lines, then
    # split at the commas.
    for c in nouns + verbs:
        c["examples"] = split_examples(" ".join(c.pop("_raw", [])))
    return {"technical_nouns": nouns, "technical_verbs": verbs}


def call_group(cmd, **kw):
    """subprocess.call, with the command in a process group of its own. When this script stops before
    the command ends, each process of the group stops too: they write nothing more."""
    p = subprocess.Popen(cmd, start_new_session=True, **kw)
    try:
        return p.wait()
    except BaseException:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass
        p.wait()
        raise


def stop(signum, frame):
    """SIGTERM becomes an exit, so that the `finally` of run_with_pymupdf removes the temporary folder."""
    sys.exit(128 + signum)


def run_with_pymupdf():
    """This Python has no pymupdf. Get pymupdf for this one run and run this script again with it.
    Install nothing in the Python of the user. Return the exit code of that run, or a message when
    pymupdf is not available."""
    if os.environ.get(AGAIN):
        return ("build-dictionary: the Python that uv or the virtual environment gave has no pymupdf. Install "
                "pymupdf in a virtual environment and run sternly build-dictionary in it.")
    again = ["-W", "ignore", str(pathlib.Path(__file__).resolve())] + sys.argv[1:]
    env = dict(os.environ, **{AGAIN: "1"})
    uv = shutil.which("uv")
    if uv:
        print("build-dictionary: this Python has no pymupdf. uv gets it for this one run.", flush=True)
        # --python: if not, uv uses the Python that a .python-version file of the current folder names.
        uv_run = [uv, "run", "--no-project", "--python", sys.executable, "--with", "pymupdf", "python"]
        if subprocess.call(uv_run + ["-c", "import pymupdf"]) != 0:
            return f"build-dictionary: uv did not get pymupdf (the message of uv is above). {NETWORK}"
        return subprocess.call(uv_run + again, env=env)
    print("build-dictionary: this Python has no pymupdf, and uv is not on the PATH. A virtual environment in a "
          "temporary folder gets it for this one run.", flush=True)
    signal.signal(signal.SIGTERM, stop)     # a timeout of the Bash tool of Claude Code sends SIGTERM
    d = tempfile.mkdtemp(prefix="sternly-pymupdf-")
    # An old pip leaves files in the temporary folder of the system. With this TMPDIR they go with d.
    pip_env = dict(os.environ, TMPDIR=d)
    try:
        if call_group([sys.executable, "-m", "venv", d], env=pip_env) != 0:
            return ("build-dictionary: Python did not make a virtual environment. Install uv "
                    "(https://docs.astral.sh/uv/), or the venv module of your Python (on Debian and Ubuntu: "
                    "sudo apt install python3-venv). Then do the command again.")
        py = os.path.join(d, "bin", "python")
        if call_group([py, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "pymupdf"],
                      env=pip_env) != 0:
            return f"build-dictionary: pip did not get pymupdf (the message of pip is above). {NETWORK}"
        return call_group([py] + again, env=env)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description="Make dictionary.json from your PDF of ASD-STE100 Issue 9.")
    ap.add_argument("pdf", help="the PDF of ASD-STE100 Issue 9")
    ap.add_argument("--out", default=str(DICT_PATH), help=f"the file to write (default: {DICT_PATH})")
    ap.add_argument("--page", type=int, help="print the parsed entries of one PDF page; write no file")
    args = ap.parse_args()
    if not pathlib.Path(args.pdf).is_file():
        sys.exit(f"{args.pdf}: not found")
    try:
        import pymupdf
    except ImportError:
        sys.exit(run_with_pymupdf())
    doc = pymupdf.open(args.pdf)
    if doc.page_count < LAST:
        sys.exit(f"{args.pdf} has {doc.page_count} pages. Issue 9 has its dictionary on PDF pages {FIRST}-{LAST}: "
                 "this file is not Issue 9, or it is not complete.")
    only = args.page
    rows = []
    for pn in range(FIRST, LAST + 1):
        rows.extend(parse_page(pn, doc[pn - 1]))
    raw_entries, problems = build_entries(rows)
    entries = [finish(e) for e in raw_entries]
    if only:
        for e in entries:
            if e["page"] <= only <= e["page_end"]:
                print(json.dumps({k: v for k, v in e.items() if k != "sub_rows"}, ensure_ascii=False, indent=1))
        return
    for e in entries:
        if e.get("problem"):
            problems.append(f"p{e['page']}: {e['headword']!r}: {e['problem']}")
    data = {
        "source": "ASD-STE100 Issue 9 (2025-01-15), Part 2 dictionary, PDF pages 149-434",
        "note": "Local reference copy for linting. Copyrighted text: do not commit or redistribute.",
        "entries": entries,
        "categories": parse_categories(doc),
        "parse_problems": problems,
    }
    out = pathlib.Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    print(f"wrote {out}")
    n_app = sum(e["approved"] for e in entries)
    print(f"{len(entries)} entries ({n_app} approved, {len(entries) - n_app} not approved)")
    print(f"{len(problems)} parse problems")
    for p in problems[:40]:
        print("  ", p)


if __name__ == "__main__":
    main()
