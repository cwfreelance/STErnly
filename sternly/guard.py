#!/usr/bin/env python3
"""guard.py: the Claude Code hook of STErnly. It keeps the Markdown that an agent writes in
ASD-STE100 (Simplified Technical English), and it can keep GitHub records short.

A repo gets the hook when it has a config file, .sternly.json, at its top level (see README.md).
The hook does nothing in a repo that has no config file. hooks/sternly-hook.sh calls this script
for three events:

- PreToolUse on Bash, `gh`. It finds each `gh` command that writes a PR body, an issue body, or a
  comment to the repo, reads the body, and denies the call when the body has an error from the STE
  checker (ste_lint.py) or is longer than its limit in the config. A change to a record that is
  there already may keep the length and the errors that the record had; it may not add to them.
- PostToolUse on Edit/Write. After a change to a file that the `files` of the config name, it runs
  the checker on the file and tells the agent the result. It does not block: the event comes after
  the file is written.
- PreToolUse on Bash, `git commit` (also `git -C <dir> commit`). It runs the checker on each such
  file that differs from HEAD (working tree, staged or not) and denies the commit when a change
  adds an error. A file may keep the errors that it had at HEAD.

An item of `files` is a group: its paths, the paths that it does not include, its mode (block, or
report: the hook tells the agent and does not stop the commit), the house rules that it turns
on (see HOUSE), and its limit (the largest number of words in a file; with no limit, a file can
have each length). A file gets the settings of the first group that has its path.

The config that the hook reads is the one of a worktree of the repo (see term_root): the worktree
that holds the body file, else the worktree of the PR's branch (--head, or the head branch that
GitHub gives for the PR number), else the worktree of the shell, else the main worktree. A refusal
names that config. So a branch can add a technical name to its term list in the PR that first
uses the name.

A change "adds" an error when the old text has no error with its key on the same line, and no
error with its key that is left over (see added). A body file path can use $NAME or ${NAME} when the
command line sets NAME once, to a literal, at the top level, before gh (see assignments).

By hand:  guard.py check <pr-body|issue-body|comment|closing> <file>     (in a worktree of the repo)
          guard.py check file <file>     (each problem of a Markdown file, and its number of words)
Tests:    python3 tests/run_tests.py

What it cannot see: a `gh` call inside a script file, `gh api graphql`, and a body it cannot read
(a shell variable that it cannot resolve, a pipe, --fill). An unreadable body is denied with the form to use. Any other
failure of this script lets the call through (exit 1 is a non-blocking error).
"""
import collections
import json
import os
import pathlib
import re
import shlex
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from paths import DICT_PATH  # noqa: E402
from rule_keys import is_known_key, key_problem  # noqa: E402

LINTER = HERE / "ste_lint.py"
CONFIG = ".sternly.json"
NAMES = {"pr-body": "PR body", "issue-body": "issue body", "comment": "comment", "closing": "closing comment"}
MAX_SHOWN = 12
KINDS = ("pr-body", "issue-body", "comment")
MODES = ("block", "report")
HOUSE = ("no-dated-notes", "no-issue-pointers", "open-list-last")


# ---------- the repo and its config ----------

def git_out(*args):
    try:
        p = subprocess.run(["git", *args], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout if p.returncode == 0 else None


def repo_of(value):
    m = re.search(r"([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", (value or "").strip())
    return f"{m.group(1)}/{m.group(2)}".lower() if m else ""


class Repo:
    """A local git repo: the worktree `here`, and the slugs (owner/name, lower case) of its remotes,
    `origin` first."""

    def __init__(self, here, slugs):
        self.here, self.slugs, self._trees = pathlib.Path(here), slugs, None

    @property
    def trees(self):
        """(path, checked-out branch or None) for each worktree, the main worktree first."""
        if self._trees is None:
            out = []
            for l in (git_out("-C", str(self.here), "worktree", "list", "--porcelain") or "").splitlines():
                if l.startswith("worktree "):
                    out.append((pathlib.Path(l[9:]), None))
                elif l == "bare" and out:
                    out.pop()
                elif l.startswith("branch refs/heads/") and out:
                    out[-1] = (out[-1][0], l[18:])
            self._trees = out or [(self.here, None)]
        return self._trees

    @property
    def checkout(self):
        return self.trees[0][0]


_REPOS = {}


def repo_at(d):
    """The Repo of the git worktree that holds the directory d, or None."""
    d = str(d)
    if d not in _REPOS:
        top = git_out("-C", d, "rev-parse", "--show-toplevel")
        slugs = []
        if top:
            remotes = (git_out("-C", d, "remote") or "").split()
            for name in sorted(remotes, key=lambda n: n != "origin"):
                slug = repo_of(git_out("-C", d, "remote", "get-url", name))
                if slug and slug not in slugs:
                    slugs.append(slug)
        _REPOS[d] = Repo(top.strip(), slugs) if top else None
    return _REPOS[d]


def registry():
    """slug -> a checkout, for a record that a shell in a different directory sends. It is the JSON
    object in the file that STERNLY_REPOS names, else in ~/.config/sternly/repos.json."""
    f = pathlib.Path(os.environ.get("STERNLY_REPOS") or pathlib.Path.home() / ".config" / "sternly" / "repos.json")
    try:
        data = json.loads(f.expanduser().read_text())
        return {str(k).lower(): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def repo_for(slug, cwd):
    """The local repo of a slug: the repo of the shell when one of its remotes has the slug, else the
    checkout that the registry gives. None: this hook has no local repo for the slug."""
    repo = repo_at(cwd)
    if repo and slug in repo.slugs:
        return repo
    path = registry().get(slug)
    return repo_at(os.path.expanduser(path)) if path else None


class ConfigError(Exception):
    pass


# A config can be for a newer version of the plugin than the one that reads it. The message about
# a key or a rule that is not known tells the user what to do then.
NEWER = "If a newer version of STErnly has this {}, update the plugin"


def glob_re(pattern):
    """A regular expression for a path glob: `*` and `?` stay in one path segment, `**/` is zero or
    more directories, `**` is each character."""
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        else:
            out.append({"*": "[^/]*", "?": "[^/]"}.get(pattern[i], re.escape(pattern[i])))
            i += 1
    return re.compile("".join(out))


def as_list(value, name):
    value = [value] if isinstance(value, str) else [] if value is None else value
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f'"{name}" must be a text or a list of texts')
    return value


class Group:
    """One item of the `files` of the config: the paths, the paths that it does not include, the mode
    (block: the hook stops a commit; report: the hook only tells the agent), the house rules, and the
    limit (the largest number of words in a file, or None: no limit)."""

    def __init__(self, g):
        g = {"paths": g} if isinstance(g, str) else g
        if not isinstance(g, dict) or "paths" not in g:
            raise ConfigError('an item of "files" must be a path, or an object with "paths"')
        extra = sorted(set(g) - {"paths", "exclude", "mode", "rules", "limit"})
        if extra:
            raise ConfigError(f'an item of "files" has a key that is not known: {", ".join(extra)}. ' + NEWER.format("key"))
        self.paths = [glob_re(x) for x in as_list(g["paths"], "paths")]
        self.exclude = [glob_re(x) for x in as_list(g.get("exclude"), "exclude")]
        self.mode = g.get("mode", "block")
        if self.mode not in MODES:
            raise ConfigError('"mode" must be "block" or "report"')
        self.house = as_list(g.get("rules"), "rules")
        bad = [r for r in self.house if r not in HOUSE]
        if bad:
            raise ConfigError(f'"rules" can have {", ".join(HOUSE)} (not correct: {", ".join(bad)}). ' + NEWER.format("rule"))
        self.limit = g.get("limit")
        if self.limit is not None and (type(self.limit) is not int or self.limit < 1):
            raise ConfigError('"limit" of an item of "files" must be a number of words, 1 or more')

    def has(self, rel):
        return any(x.fullmatch(rel) for x in self.paths) and not any(x.fullmatch(rel) for x in self.exclude)


class Rules:
    """The config of a repo, as the worktree `root` has it."""

    def __init__(self, cfg, root, checkout):
        self.root, self.file = pathlib.Path(root), pathlib.Path(root) / CONFIG
        rec = cfg.get("records", {})
        if not isinstance(rec, (dict, bool)):
            raise ConfigError('"records" must be an object, or false')
        self.records = rec is not False
        rec = rec if isinstance(rec, dict) else {}
        lim = rec.get("limits") or {}
        bad = [k for k, v in lim.items() if k not in ("pr-body", "issue-body", "comment") or type(v) is not int] \
            if isinstance(lim, dict) else ["limits"]
        if bad:
            raise ConfigError('"limits" can have "pr-body", "issue-body", and "comment", each a number of words '
                              f"(not correct: {', '.join(bad)})")
        self.limits = lim
        self.closing_lines = rec.get("closing-comment-lines")
        if self.closing_lines is not None and type(self.closing_lines) is not int:
            raise ConfigError('"closing-comment-lines" must be a number')
        self.unlimited = tuple(as_list(rec.get("unlimited-title-prefixes"), "unlimited-title-prefixes"))
        self.titles, self.commit_messages = rec.get("titles", False), cfg.get("commit-messages", False)
        if not isinstance(self.titles, bool) or not isinstance(self.commit_messages, bool):
            raise ConfigError('"titles" and "commit-messages" must be true or false')
        kinds = rec.get("kinds")
        self.kinds = KINDS if kinds is None else tuple(as_list(kinds, "kinds"))
        if any(k not in KINDS for k in self.kinds):
            raise ConfigError(f'"kinds" can have {", ".join(KINDS)}')
        files = cfg.get("files")
        files = [files] if isinstance(files, (str, dict)) else [] if files is None else files
        if not isinstance(files, list):
            raise ConfigError('"files" must be a list')
        self.groups = [Group(g) for g in files]
        self.terms = [self.root / t for t in as_list(cfg.get("terms"), "terms")]
        self.glossary = [self.root / g for g in as_list(cfg.get("glossary"), "glossary")]
        self.glossary_exclude = as_list(cfg.get("glossary-exclude"), "glossary-exclude")
        d = cfg.get("dictionary")
        if d is not None and not isinstance(d, str):
            raise ConfigError('"dictionary" must be a path')
        self.dictionary = pathlib.Path(checkout) / pathlib.Path(d).expanduser() if d else DICT_PATH
        self.level, self.rule_levels = cfg.get("level", "standard"), cfg.get("rule-levels") or {}
        if self.level not in ("strict", "standard", "lite"):
            raise ConfigError('"level" must be "strict", "standard", or "lite"')
        if not isinstance(self.rule_levels, dict) or any(v not in ("error", "check", "off") for v in self.rule_levels.values()):
            raise ConfigError('"rule-levels" gives "error", "check", or "off" to a rule number or to a type of finding')
        bad = [k for k in self.rule_levels if not is_known_key(k)]
        if bad:
            raise ConfigError(f'"rule-levels": {key_problem(bad[0])}')

    def glossary_args(self):
        """The arguments that give the glossary files of the config to the checker."""
        out = []
        for g in self.glossary:
            out += ["--glossary", str(g)]
        for x in self.glossary_exclude:
            out += ["--glossary-exclude", x]
        return out

    def level_args(self):
        """The arguments that give the levels of the config to the checker."""
        out = ["--level", self.level] if self.level != "standard" else []
        for key, level in self.rule_levels.items():
            out += ["--rule", f"{key}={level}"]
        return out

    def group_of(self, rel):
        """The first group of `files` that has this path, or None."""
        return next((g for g in self.groups if g.has(rel)), None)


def rules_of(repo, root=None):
    """The Rules of a repo: from the config of `root` (a worktree), else of the main worktree, else of
    the worktree of the repo object. None when none of them has a config: the hook does not guard the
    repo. A config that is not correct raises ConfigError."""
    seen = []
    for r in (root, repo.checkout, repo.here):
        if r is None or str(r) in seen:
            continue
        seen.append(str(r))
        f = pathlib.Path(r) / CONFIG
        if f.is_file():
            try:
                cfg = json.loads(f.read_text())
            except ValueError as e:
                raise ConfigError(f"{f} is not correct JSON ({e})")
            if not isinstance(cfg, dict):
                raise ConfigError(f"{f} must be a JSON object")
            try:
                return Rules(cfg, r, repo.checkout)
            except ConfigError as e:
                raise ConfigError(f"{f}: {e}")
    return None


def term_root(repo, cwd=None, body_path=None, branch=None):
    """The worktree whose config the hook reads: the one that holds the body file, else the one
    with the PR's branch checked out (branch: a function that gives the branch or None, called only
    here), else the one of the shell, else the main worktree."""
    trees = repo.trees

    def holder(p):
        if not p:
            return None
        real = os.path.realpath(p)
        hits = [w for w, _ in trees if real == os.path.realpath(w) or real.startswith(os.path.realpath(w) + os.sep)]
        return max(hits, key=lambda w: len(os.path.realpath(w)), default=None)     # the deepest: worktrees can nest
    root = holder(body_path)
    if root is None and branch:
        b = branch()
        root = next((w for w, wb in trees if b and wb == b), None)
    return root or holder(cwd) or repo.checkout


# ---------- the text of a record ----------

def clean(body):
    """The text that is examined: no code blocks, block quotes, HTML comments, attribution line."""
    body = re.sub(r"<!--.*?-->", "", body.replace("\r\n", "\n"), flags=re.S)
    out, fence = [], None
    for line in body.split("\n"):
        s = line.strip()
        m = re.match(r"(`{3,}|~{3,})", s)
        if fence:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
                fence = None
            continue
        if m:
            fence = m.group(1)
            continue
        if s.startswith(">") or s.startswith("\U0001F916 Generated with"):
            continue
        out.append(line)
    return "\n".join(out)


def words(text):
    return sum(1 for w in text.split() if re.search(r"\w", w))


def ste_errors(rules, text):
    """(errors, problem). errors: dicts with src, msg, key. problem: why the checker did not run."""
    if not text.strip():
        return [], None
    missing = [str(p) for p in rules.terms + rules.glossary if not p.is_file()]
    if missing:
        return [], f"{rules.file} names a file that is not there ({', '.join(missing)})"
    if not rules.dictionary.is_file():
        return [], (f"the dictionary is not there ({rules.dictionary}). The user makes it one time from a PDF of "
                    "ASD-STE100 Issue 9: in Claude Code, the user types /sternly:setup. In a terminal: "
                    "sternly build-dictionary <PDF>")
    with tempfile.TemporaryDirectory() as d:
        f = pathlib.Path(d) / "record.md"
        f.write_text(text)
        args = [sys.executable, "-W", "ignore", str(LINTER), str(f), "--dictionary", str(rules.dictionary), "--json"]
        for t in rules.terms:
            args += ["--terms", str(t)]
        p = subprocess.run(args + rules.glossary_args() + rules.level_args(), capture_output=True, text=True, timeout=120)
    if p.returncode not in (0, 1):
        return [], "the STE checker stopped: " + (p.stderr.strip().splitlines() or ["no message"])[-1][:200]
    lines = text.split("\n")
    errors = []
    for f in json.loads(p.stdout)["files"][0]["findings"]:
        if f["severity"] == "error":
            n = f.get("line", 0)
            # The key says which errors are "the same" when a change is compared with the old record:
            # a word error by its word, a phrase or sentence error only by its type.
            word = (f.get("word") or "").lower()
            errors.append({"src": lines[n - 1].strip() if 0 < n <= len(lines) else "", "line": n,
                           "msg": f'[{f["rule"]}] {f["message"]}',
                           "key": (f["rule"], f["type"], word if f["type"] == "not-approved" or " " not in word else "")})
    return errors, None


def config_note(rules):
    """The clause that names the config that gave the term lists to the checker."""
    return f"the hook read {rules.file}"


def added(new, old):
    """The items of `new` that `old` does not have. An item is (key, source line, value). A new item
    cancels an old one with the same key and the same line first; the items that are left then cancel
    by key only (an edited line may keep its old error). The checker's --base flag uses the same rule."""
    pairs = collections.Counter((k, s) for k, s, _ in old)
    rest = []
    for k, s, v in new:
        if pairs[(k, s)] > 0:
            pairs[(k, s)] -= 1
        else:
            rest.append((k, v))
    keys = collections.Counter()
    for (k, _), n in pairs.items():
        keys[k] += n
    out = []
    for k, v in rest:
        if keys[k] > 0:
            keys[k] -= 1
        else:
            out.append(v)
    return out


def ste_items(errors):
    return [(e["key"], e["src"], e) for e in errors]


def show_errors(errors):
    out = []
    for e in errors[:MAX_SHOWN]:
        out.append(f"  in “{e['src'][:70]}{'…' if len(e['src']) > 70 else ''}”: {e['msg'][:230]}")
    if len(errors) > MAX_SHOWN:
        out.append(f"  … and {len(errors) - MAX_SHOWN} more")
    return out


def check_record(rules, kind, body, old=None, unlimited=None):
    """Problems of one record, as lines of text. Empty when the record can go. unlimited: a function
    that is True when the title of the issue lifts the limit, called only when an issue body is longer
    than its limit."""
    problems = []
    new = clean(body)
    limit = rules.limits.get("comment" if kind == "closing" else kind)
    if kind == "closing" and rules.closing_lines is not None:
        n = sum(1 for l in new.split("\n") if l.strip())
        if n > rules.closing_lines:
            problems.append(f"- Length: a closing comment has {rules.closing_lines} line(s) at most. This one has {n} lines.")
    elif limit is not None:
        allowed = limit if old is None else max(limit, words(clean(old)))
        n = words(new)
        if n > allowed and not (kind == "issue-body" and unlimited and unlimited()):
            problems.append(f"- Length: {n} words. The {NAMES[kind]} limit is {limit}"
                            + (f", and the record had {allowed} before this change" if allowed > limit else "")
                            + f" ({rules.file}). Make the text shorter: give each fact one time, and point to its home."
                            + (" An issue has no limit when its title starts with "
                               + " or ".join(f"`{p}`" for p in rules.unlimited) + "." if rules.unlimited else ""))
    errors, problem = ste_errors(rules, new)
    if old is not None and errors and not problem:
        # A change may keep the errors that the record had; it may not add one.
        errors = added(ste_items(errors), ste_items(ste_errors(rules, clean(old))[0]))
    if problem:
        problems.append(f"- STE: {problem}. Stop and tell the user. Do not send the record a different way.")
    elif errors:
        scope = "that this change adds" if old is not None else "in the text"
        problems.append(f"- STE: {len(errors)} error(s) from the checker {scope} ({config_note(rules)}):")
        problems += show_errors(errors)
    return problems


# ---------- reading a shell command ----------

HEREDOC_START = re.compile(r"(?<!<)<<(?!<)(-?)[ \t]*(?:'([^'\n]+)'|\"([^\"\n]+)\"|\\?([\w.+-]+))")
SEPARATOR_CHARS = set(";&|()")
PUNCT = set("();<>|&")
UNRESOLVED = re.compile(r"\$\(|\$\{|\$[A-Za-z_]|`")
LITERAL_DOLLAR, LITERAL_TICK = "", ""   # a `$` or a backtick that the shell does not expand
# A `gh` word after one of these is an argument, not a command. After any other word (timeout, nice,
# xargs, find -exec, ...) it is taken as a command and examined.
NOT_RUNNERS = {"echo", "printf", "grep", "rg", "git", "cat", "ls", "head", "tail", "wc", "man", "which", "type",
               "brew", "test", "[", "[[", "diff", "open", "code", "touch", "mkdir", "rm", "cp", "mv", "jq", "sed", "awk"}
# These only read their file arguments.
READERS = {"test", "[", "[[", "cat", "wc", "ls", "head", "tail", "grep", "rg", "stat", "file", "diff", "cmp", "echo",
           "printf", "open", "less", "md5", "shasum"}
COPIERS = {"cp", "mv", "install", "rsync", "ln"}    # they write only their last argument
VALUE_FLAGS = {
    "--body", "-b", "--body-file", "-F", "--title", "-t", "--repo", "-R", "--label", "-l", "--assignee", "-a",
    "--milestone", "-m", "--project", "-p", "--base", "-B", "--head", "-H", "--reviewer", "-r", "--template", "-T",
    "--add-label", "--remove-label", "--add-assignee", "--remove-assignee", "--add-reviewer", "--remove-reviewer",
    "--add-project", "--remove-project", "--reason", "--parent", "--add-sub-issue", "--remove-sub-issue",
    "--json", "--jq", "-q", "--recover", "--duplicate-of", "--comment", "-c",
}
API_VALUE_FLAGS = {"-H", "--header", "-f", "--raw-field", "-F", "--field", "--input", "-q", "--jq", "-t", "--template",
                   "--hostname", "--cache", "-X", "--method", "-p", "--preview", "-R", "--repo"}
HOW = ("Give the body as a file: write it with the Write tool, in a step before this one, then use "
       "--body-file <absolute path> (for gh api: -F body=@<absolute path>, or --input <absolute path of a JSON file>).")


class Unreadable(Exception):
    pass


def lift_heredocs(cmd, docs=None):
    """Replace each heredoc with a word __HEREDOC_n__. docs[n] = (text, the delimiter had quotes)."""
    lines, out, docs, i = cmd.split("\n"), [], list(docs or []), 0
    while i < len(lines):
        line, pending = lines[i], []

        def repl(m):
            pending.append((m.group(2) or m.group(3) or m.group(4), bool(m.group(1)), not m.group(4)))
            return f" __HEREDOC_{len(docs) + len(pending) - 1}__ "
        new, j, bodies = HEREDOC_START.sub(repl, line), i + 1, []
        for delim, strip_tabs, quoted in pending:
            body = []
            while j < len(lines) and (lines[j].lstrip("\t") if strip_tabs else lines[j]) != delim:
                body.append(lines[j].lstrip("\t") if strip_tabs else lines[j])
                j += 1
            if j >= len(lines):     # no end line: this `<<` is not a heredoc
                bodies = None
                break
            bodies.append(("\n".join(body), quoted))
            j += 1
        if pending and bodies is not None:
            docs += bodies
            out.append(new)
            i = j
        else:
            out.append(line)
            i += 1
    return "\n".join(out), docs


def plain(text):
    """The command with: comments removed, continued lines joined, each unquoted newline as ` ; `,
    the fd number of a redirect removed, and each `$` or backtick that the shell keeps as it is
    (in single quotes, or after a backslash) changed to a private character."""
    out, q, i, word_start = [], None, 0, True
    while i < len(text):
        c, nxt = text[i], text[i + 1:i + 2]
        if q == "'":
            q = None if c == "'" else q
            out.append({"$": LITERAL_DOLLAR, "`": LITERAL_TICK}.get(c, c))
        elif c == "\\" and nxt:
            if nxt == "\n":
                pass
            elif nxt in "$`":
                out.append(LITERAL_DOLLAR if nxt == "$" else LITERAL_TICK)
            else:
                out += [c, nxt]
            i += 1
            word_start = False
        elif q == '"':
            q = None if c == '"' else q
            out.append(c)
        elif c in "'\"":
            q = c
            out.append(c)
            word_start = False
        elif c == "#" and word_start:
            while i < len(text) and text[i] != "\n":
                i += 1
            continue
        elif c == "\n" or c == "`":      # an unquoted backtick starts or ends a command
            out.append(" ; ")
            word_start = True
        else:
            if c in "<>" and (not out or out[-1] not in "<>"):
                j = len(out)
                while j > 0 and out[j - 1].isdigit():
                    j -= 1
                if j < len(out) and (j == 0 or out[j - 1][-1] in " \t;&|("):
                    del out[j:]
            out.append(c)
            word_start = c in " \t;&|("
        i += 1
    return "".join(out)


def restore(s):
    return s.replace(LITERAL_DOLLAR, "$").replace(LITERAL_TICK, "`")


OPENERS = {"if", "while", "until", "for", "select", "case", "{", "function"}
CLOSERS = {"fi", "done", "esac", "}"}
INSIDE = OPENERS | CLOSERS | {"then", "else", "elif", "do"}


def scan(text):
    """The simple commands of a command line, each as (tokens with the redirects still inside, the
    separator before it, the separator after it, True when it is at the top level: not in ( ), not in
    a loop, a condition, a case, a block, or a function)."""
    lex = shlex.shlex(text, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""
    segs, cur, prev, depth, nest, broken, top = [], [], "", 0, 0, False, True
    for t in lex:
        if set(t) <= SEPARATOR_CHARS:
            if cur:
                segs.append((cur, prev, t, top))
                cur = []
            prev = t
            depth += t.count("(") - t.count(")")
        else:
            if not cur:
                nest += (t in OPENERS) - (t in CLOSERS)
                top = depth == 0 and nest == 0 and not broken and t not in INSIDE
            cur.append(t)
            if set(t) <= PUNCT:
                depth += t.count("(") - t.count(")")
        broken = broken or depth < 0 or nest < 0     # a `)` of a case pattern, for example: no top level after it
    if cur:
        segs.append((cur, prev, None, top))
    return segs


def segments_of(text):
    """The simple commands of a command line, each as a list of tokens (redirects still inside)."""
    return [s[0] for s in scan(text)]


ASSIGNMENT = re.compile(r"([A-Za-z_]\w*)=(.*)", re.S)
VAR_REF = re.compile(r"\$\{([A-Za-z_]\w*)\}|\$([A-Za-z_]\w*)")
SOURCING = {"eval", "source", "."}


def assignments(scanned, text):
    """NAME -> (value, index of its simple command), for each variable that this hook can resolve the
    same way as the shell: the command line sets it once, to a literal, in a simple command of only
    assignments at the top level, after `;` or at the start and before `;`, `&&`, or the end.
    `text` is the plain command line, where the other forms that can set a variable are looked for."""
    if any(ws and os.path.basename(ws[0]) in SOURCING for ws in (words_of(s)[0] for s, *_ in scanned)):
        return {}
    found, bad = {}, set()
    for i, (seg, prev, nxt, top) in enumerate(scanned):
        ms = [ASSIGNMENT.fullmatch(t) for t in seg]
        if not all(ms):
            continue
        ok = top and prev in ("", ";") and nxt in (None, ";", "&&")
        for m in ms:
            name, value = m.group(1), m.group(2)
            if name in found or not ok or not value or re.search(r"[`~]|__HEREDOC_|__PROCSUB__|\$(?!\{?[A-Za-z_])", value):
                bad.add(name)
            found[name] = (value, i)
    out = {}
    for name, (value, i) in found.items():
        targets = len(re.findall(rf"(?<![\w$]){name}\s*(?:\[|\+=|=(?!=))", text))
        other = re.search(rf"\$\{{{name}:?[=?]|\b(?:for|select|read|export|declare|typeset|local|readonly|unset|"
                          rf"getopts|mapfile|readarray|let|printf|vared|zparseopts|alias|set)\b[^;&|]*?(?<![\w$]){name}\b", text)
        if name in bad or targets != 1 or other:
            continue
        refs = [m.group(1) or m.group(2) for m in VAR_REF.finditer(value)]
        if all(r in out and out[r][1] < i for r in refs):     # a variable in the value: only one set before
            value = expand(value, out)
            if not UNRESOLVED.search(value):
                out[name] = (value, i)
    return out


def expand(s, variables, before=None):
    """s with each $NAME and ${NAME} that `variables` has (set in a simple command before `before`) replaced."""
    def sub(m):
        v = variables.get(m.group(1) or m.group(2))
        return m.group(0) if v is None or (before is not None and v[1] >= before) else v[0]
    return VAR_REF.sub(sub, s)


def words_of(seg):
    """(the words of a simple command without its redirects, the files that its redirects write)."""
    out, written, i = [], [], 0
    while i < len(seg):
        t = seg[i]
        if set(t) <= PUNCT:
            if "(" in t:                 # <( ... ): a process substitution
                out.append("__PROCSUB__")
                break
            if ">" in t and "&" not in t and i + 1 < len(seg):
                written.append(seg[i + 1])
            i += 2
            continue
        out.append(t)
        i += 1
    return out, written


def flag_values(args, value_flags):
    """(flags in the sequence of the command as (name, value), positionals)."""
    flags, pos, i = [], [], 0
    while i < len(args):
        a = args[i]
        if a.startswith("--") and "=" in a:
            flags.append(tuple(a.split("=", 1)))
        elif a in value_flags:
            flags.append((a, args[i + 1] if i + 1 < len(args) else None))
            i += 1
        elif a.startswith("-") and a != "-":
            flags.append((a, None))
        else:
            pos.append(a)
        i += 1
    return flags, pos


def last(flags, *names):
    """The value of the last flag with one of these names (gh uses the last one). (found, value)."""
    for name, value in reversed(flags):
        if name in names:
            return True, value
    return False, None


def skip_flags(args):
    """(index of the first word that is not a flag, the value of a -R/--repo before it)."""
    i, repo = 0, None
    while i < len(args):
        a = args[i]
        if a in ("-R", "--repo") and i + 1 < len(args):
            repo, i = args[i + 1], i + 2
        elif a.startswith("--repo="):
            repo, i = a.split("=", 1)[1], i + 1
        elif a.startswith("-") and a != "-":
            i += 1
        else:
            return i, repo
    return None, repo


class Context:
    def __init__(self, cwd, heredocs, segments, variables=None):
        self.cwd, self.heredocs, self.segments, self.variables = cwd, heredocs, segments, variables or {}
        self.body_path = None       # the real path of the last body file that from_file read

    def heredoc(self, n):
        text, quoted = self.heredocs[n]
        if not quoted and UNRESOLVED.search(text):
            raise Unreadable("the heredoc has no quotes around its delimiter, so the shell changes each `$` and "
                             "backtick in the body: use <<'EOF'")
        return text

    def literal(self, value):
        """The text of a body given on the command line."""
        if value is None or value == "__PROCSUB__":
            raise Unreadable("the body flag has no value that this hook can read")
        m = re.fullmatch(r"\$\(\s*cat\s+__HEREDOC_(\d+)__\s*\)", value.strip())
        if m:
            return self.heredoc(int(m.group(1)))
        if UNRESOLVED.search(value) or "__HEREDOC_" in value:
            raise Unreadable("the body has a shell variable, a command substitution, or a backtick")
        return restore(value)

    def path(self, p):
        """The real path of a word. A variable that the hook can resolve is replaced, in each place."""
        f = pathlib.Path(os.path.expanduser(restore(expand(p, self.variables))))
        return os.path.realpath(f if f.is_absolute() else pathlib.Path(self.cwd) / f)

    def writes(self, seg, f, given):
        """True when this simple command can change the file f (given: the forms of the path that the
        command line has)."""
        ws, written = words_of(seg)
        if f in [self.path(w) for w in written]:
            return True
        k = next((n for n, w in enumerate(ws) if not re.match(r"[A-Za-z_]\w*=", w)), None)
        if k is None:
            return False
        cmd, args = os.path.basename(ws[k]), ws[k + 1:]
        hits = [n for n, w in enumerate(args) if not w.startswith("-") and self.path(w) == f]
        if not hits and not any(f in x or any(restore(g) in x for g in given)
                                for w in args for x in (restore(w), restore(expand(w, self.variables)))):
            return False
        if cmd in READERS or cmd == "sternly" or any(a.endswith(("ste_lint.py", "guard.py")) for a in args):
            return False
        if cmd in COPIERS:
            return bool(hits) and hits[-1] == len(args) - 1
        if cmd == "sed":
            return any(a.startswith("-i") or a == "--in-place" for a in args)
        return True     # a command that this hook does not know has the file in its arguments

    def from_file(self, path, args, me):
        """The text of a body given as a file. `me` is the simple command that has the gh call."""
        if path is None or path == "__PROCSUB__":
            raise Unreadable("the body file is a process substitution or has no value")
        if path == "-":
            for a in args:
                m = re.fullmatch(r"__HEREDOC_(\d+)__", a)
                if m:
                    return self.heredoc(int(m.group(1)))
            raise Unreadable("the body comes from a pipe or a redirect")
        given = {path}
        if UNRESOLVED.search(path):
            # $NAME or ${NAME} that this command line sets to a literal before the gh call (see assignments)
            resolved = expand(path, self.variables, next(n for n, s in enumerate(self.segments) if s is me))
            if UNRESOLVED.search(resolved):
                raise Unreadable(f"the path of the body file has a shell variable ({restore(path)}) that this hook "
                                 "cannot resolve. It resolves only NAME=<literal> set once, at the top level, before gh")
            path = resolved
            given.add(path)
        f = self.path(path)
        if any(seg is not me and self.writes(seg, f, given) for seg in self.segments):
            raise Unreadable(f"this command also writes the body file ({f}), so the hook cannot read the text that gh will send")
        if not os.path.isfile(f):
            raise Unreadable(f"the body file is not there yet ({f})")
        self.body_path = f
        return pathlib.Path(f).read_text(errors="replace")


def cwd_repo(cwd):
    """The slug of the repo of a directory (the remote `origin`, else the first remote), or ""."""
    repo = repo_at(cwd)
    return repo.slugs[0] if repo and repo.slugs else ""


def guarded(slug, cwd):
    """The local Repo of a slug when this hook guards its records, else None."""
    repo = repo_for(slug, cwd) if slug else None
    if not repo:
        return None
    try:
        rules = rules_of(repo, repo.here)
    except ConfigError:
        return repo         # a config that is not correct: examine() denies the record and says why
    return repo if rules and rules.records else None


def gh_read(path, jq):
    try:
        p = subprocess.run(["gh", "api", path, "--jq", jq], capture_output=True, text=True, timeout=20)
        return p.stdout if p.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def record_of(args, env_repo, ctx, me):
    """None when the gh command writes no record to a repo that this hook guards, else (kind, body, path
    of the live record or None, the slug of the repo, the PR as ("branch", name) or ("number", n) or None,
    the title that the command sets or None)."""
    i, repo1 = skip_flags(args)
    if i is None:
        return None
    group, rest = args[i], args[i + 1:]
    if group == "api":
        return api_record(rest, ctx, me)
    j, repo2 = skip_flags(rest)
    if group not in ("pr", "issue") or j is None:
        return None
    sub, rest = rest[j], rest[j + 1:]
    review = (group, sub) == ("pr", "review")
    # in `gh pr review`, --comment/-c, -a and -r are switches with no value
    flags, pos = flag_values(rest, VALUE_FLAGS - {"--comment", "-c", "-a", "-r"} if review else VALUE_FLAGS)
    target = pos[0] if pos else ""
    url = re.search(r"github\.com/([\w.-]+/[\w.-]+)/(?:issues|pull)/(\d+)", target)
    found, repo = last(flags, "--repo", "-R")
    repo = repo_of(repo) if found else repo_of(repo2 or repo1 or env_repo) or (url.group(1).lower() if url else cwd_repo(ctx.cwd))
    if not guarded(repo, ctx.cwd):
        return None
    number = url.group(2) if url else (target if target.isdigit() else None)
    live = f"repos/{repo}/issues/{number}" if number else None
    found, head = last(flags, "--head", "-H")
    pr = (None if group != "pr" else ("branch", head.split(":")[-1]) if sub == "create" and head and not UNRESOLVED.search(head)
          else ("number", number) if number else None)
    found, title = last(flags, "--title", "-t")
    title = (restore(title) if title and not UNRESOLVED.search(title) else "") if found else None

    if sub in ("close", "reopen"):
        found, text = last(flags, "--comment", "-c")
        return ("closing" if sub == "close" else "comment", ctx.literal(text), None, repo, pr, None) if found else None
    if review or sub == "comment":
        kind, live = "comment", None
    elif sub == "create":
        kind, live = ("pr-body" if group == "pr" else "issue-body"), None
    elif sub == "edit":
        kind = "pr-body" if group == "pr" else "issue-body"
    else:
        return None
    for name, value in reversed(flags):
        if name in ("--body", "-b"):
            return kind, ctx.literal(value), live, repo, pr, title
        if name in ("--body-file", "-F"):
            return kind, ctx.from_file(value, rest, me), live, repo, pr, title
    if sub == "create" and any(n in ("--fill", "-f", "--fill-first", "--fill-verbose", "--template", "-T") for n, _ in flags):
        raise Unreadable("the body comes from --fill or from a template")
    return (kind, "", live, repo, pr, title) if title and kind != "comment" else None     # only the title is examined


def api_record(args, ctx, me):
    flags, pos = flag_values(args, API_VALUE_FLAGS)
    if not pos or pos[0].lstrip("/").startswith("graphql"):
        return None
    path = pos[0].lstrip("/").split("?")[0]
    if "{owner}/{repo}" in path:
        path = path.replace("{owner}/{repo}", cwd_repo(ctx.cwd))
    m = re.fullmatch(r"repos/([\w.-]+/[\w.-]+)/(.+)", path)
    if not m or not guarded(m.group(1).lower(), ctx.cwd):
        return None
    repo, sub = m.group(1).lower(), m.group(2)
    fields = [(n, v) for n, v in flags if n in ("-f", "--raw-field", "-F", "--field") and v]
    has_input, input_file = last(flags, "--input")
    method = (last(flags, "-X", "--method")[1] or next((a[2:] for a in args if re.fullmatch(r"-X[A-Za-z]+", a)), None)
              or ("POST" if fields or has_input else "GET")).upper()
    if method not in ("POST", "PATCH", "PUT"):
        return None

    body, title = None, None
    for name, v in fields:
        if v.startswith("body="):
            typed = name in ("-F", "--field")
            body = ctx.from_file(v[6:], args, me) if typed and v[5:6] == "@" else ctx.literal(v[5:])
        if v.startswith("title="):
            title = restore(v[6:]) if not UNRESOLVED.search(v[6:]) else ""
    if body is None and has_input:
        raw = ctx.from_file(input_file, args, me)
        try:
            data = json.loads(raw)
            body, title = data.get("body"), data.get("title", title)
        except (ValueError, AttributeError):
            raise Unreadable("the --input file is not a JSON object")
    if not isinstance(body, str):
        return None
    title = title if isinstance(title, str) or title is None else ""

    if re.fullmatch(r"(issues|pulls)", sub):
        return ("pr-body" if sub == "pulls" else "issue-body"), body, None, repo, None, title
    number = re.fullmatch(r"(issues|pulls)/(\d+)", sub)
    if number:
        live = f"repos/{repo}/issues/{number.group(2)}"    # issues/N is also the path of a PR's body
        is_pr = number.group(1) == "pulls" or (gh_read(live, 'has("pull_request")') or "").strip() == "true"
        return ("pr-body" if is_pr else "issue-body"), body, live, repo, (("number", number.group(2)) if is_pr else None), title
    if re.search(r"(^|/)(comments|reviews|replies)(/|$)", sub):
        pull = re.match(r"pulls/(\d+)/", sub)
        return ("comment", body, (path if re.search(r"/(comments|reviews)/\d+$", sub) else None), repo,
                ("number", pull.group(1)) if pull else None, None)
    return None


# ---------- the two hook events ----------

def deny(reason):
    json.dump({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                      "permissionDecisionReason": reason}}, sys.stdout)
    sys.exit(0)


def examine(cmd, cwd, depth=0, docs=None):
    text, heredocs = lift_heredocs(cmd, docs)
    try:
        flat = plain(text)
        scanned = scan(flat)
    except ValueError:
        writes = re.search(r"\bgh\b[^;&|]*?\b(create|edit|comment|review|close|reopen)\b[\s\S]*?\s(--body|-b|--body-file|-F|--comment|-c)\b", cmd) \
            or re.search(r"\bgh\b[^;&|]*?\bapi\b[\s\S]*?\s(-X\s*(POST|PATCH|PUT)|--method\s+(POST|PATCH|PUT)|-f|-F|--field|--raw-field|--input)\b", cmd)
        if writes and (guarded(cwd_repo(cwd), cwd) or any(s in cmd.lower() and guarded(s, cwd) for s in registry())):
            deny("sternly: the command has quotes that this hook cannot read, so it cannot examine the record. " + HOW)
        return
    segments = [s[0] for s in scanned]
    ctx, env_repo = Context(cwd, heredocs, segments, assignments(scanned, flat)), None
    for seg in segments:
        ws, _ = words_of(seg)
        for w in ws:
            if w.startswith("GH_REPO="):
                env_repo = w.split("=", 1)[1]
        if depth < 4:
            # a command inside $( ) or backticks inside one word, for example in double quotes
            for w in ws:
                if "$(" in w and ")" in w[w.index("$("):]:
                    examine(restore(w[w.index("$(") + 2:w.rindex(")")]), cwd, depth + 1, heredocs)
                if w.count("`") >= 2:
                    examine(restore(w[w.index("`") + 1:w.rindex("`")]), cwd, depth + 1, heredocs)
        k = next((n for n, w in enumerate(ws) if w == "gh" or w.endswith("/gh")), None)
        shell = next((n for n, w in enumerate(ws) if os.path.basename(w) in ("bash", "sh", "zsh", "eval")), None)
        if shell is not None and (k is None or shell < k):
            c = next((n for n, w in enumerate(ws) if n > shell and re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", w)), None)
            script = ws[shell + 1:] if os.path.basename(ws[shell]) == "eval" else ws[c + 1:c + 2] if c is not None else []
            if script and depth < 4:
                examine(restore(" ".join(script)), cwd, depth + 1, heredocs)
            continue
        command = next((os.path.basename(w) for w in ws if not re.match(r"[A-Za-z_]\w*=", w)), "")
        if k is None or command in NOT_RUNNERS:
            continue
        ctx.body_path = None
        try:
            rec = record_of(ws[k + 1:], env_repo, ctx, seg)
        except Unreadable as e:
            deny(f"sternly: this hook cannot read the record ({e}). {HOW}")
        if not rec:
            continue
        kind, body, live, slug, pr, title = rec
        old = gh_read(live, ".body") if live else None
        # the PR's branch: given by --head, else asked from GitHub (a failure gives None: the next step of term_root)
        branch = (None if not pr else (lambda: pr[1]) if pr[0] == "branch"
                  else (lambda: (gh_read(f"repos/{slug}/pulls/{pr[1]}", ".head.ref") or "").strip() or None))
        repo = repo_for(slug, ctx.cwd)
        try:
            rules = rules_of(repo, term_root(repo, ctx.cwd, ctx.body_path, branch))
        except ConfigError as e:
            deny(f"sternly: gh did not send this {NAMES[kind]}: the config is not correct. {e}. Stop and tell the user.")
        if not rules or not rules.records or ("comment" if kind == "closing" else kind) not in rules.kinds:
            continue
        unlimited = lambda: bool(rules.unlimited) and (
            title if title is not None else (gh_read(live, ".title") or "") if live else "").startswith(rules.unlimited)
        problems = check_record(rules, kind, body, old, unlimited)
        if rules.titles and title and kind in ("pr-body", "issue-body"):
            # The title is examined as a heading. A change to a title can keep the errors of the old title.
            errors = ste_errors(rules, "# " + title)[0]
            old_title = (gh_read(live, ".title") or "").strip() if live and errors else ""
            if old_title:
                errors = added(ste_items(errors), ste_items(ste_errors(rules, "# " + old_title)[0]))
            if errors:
                problems.append(f"- Title: {len(errors)} error(s) from the checker ({config_note(rules)}):")
                problems += show_errors(errors)
        if problems:
            deny(f"sternly: gh did not send this {NAMES[kind]}.\n" + "\n".join(problems)
                 + "\nCorrect the text and send it again. Code blocks and block quotes are not examined.")


def pre_bash(data):
    cmd = (data.get("tool_input") or {}).get("command", "")
    cwd = data.get("cwd") or os.getcwd()
    if re.search(r"(^|[\s;&|(`/'\"])gh\s", cmd):
        examine(cmd, cwd)
    if "commit" in cmd:
        commit_check(cmd, cwd)


# ---------- the house rules of a group of files ----------
# A group of `files` can turn on these rules (HOUSE). They are for a document that gives only the
# text that is applicable at this time, such as a decision record:
#   no-dated-notes      no paragraph with a date label (**Change 2026-11-23.**, **Amended ...**)
#   no-issue-pointers   no pointer to an issue, a PR, or a comment, but in an item of the Open list
#   open-list-last      one Open list at most (heading `## Open`), and it is the last section

# A label that starts a paragraph about a change: **Change 2026-11-23.**, **Amended ...**, and the like.
# "Change", "Update", and "Revision" are a label only with a number (a date) in it.
DATED_LABEL = re.compile(r"\*\*\s*(?:(?:Change|Update|Revision)\b[^*\n]*\d|(?:Changed|Amended|Amendment|Updated|Superseded|Revised)\b)[^*\n]*\*\*", re.I)
# A pointer to an issue, a PR, or a comment: #12, issue #12, PR #12, a github.com URL of one.
POINTER = re.compile(r"github\.com/[\w.-]+/[\w.-]+/(?:issues|pull|pulls|discussions)/(\d+)[^\s)>\]]*|(?<![\w&#/])#(\d+)\b")
OPEN_HEADING = re.compile(r"\s{0,3}(?:#{1,6}\s+Open\s*#*|\*\*Open[.:]?\*\*[.:]?|Open:)\s*$")
HEADING = re.compile(r"\s{0,3}#{1,6}\s")
LIST_ITEM = re.compile(r"\s*(?:[-*+]|\d+[.)])\s+\S")


HOUSE_OF = {"label": "no-dated-notes", "pointer": "no-issue-pointers", "open-lists": "open-list-last",
            "open-not-last": "open-list-last"}
HOUSE_TEXT = {
    "label": "A paragraph with a date label: {}. The file gives only the text that is applicable at this time: change "
             "the text in its place, with no date and no line about the change. Git keeps the previous text.",
    "pointer": "A pointer to an issue, a PR, or a comment: {}. If the fact is necessary, write the fact in the file; if "
               "not, remove the pointer. Only an item of the Open list can give the number of its open issue.",
    "open-lists": "The file has {}. It can have one: its last section, with the heading `## Open`.",
    "open-not-last": "The Open list is not the last section: {} is after it and is not one of its items. Text that is "
                     "not an open item goes above the list.",
}


def plain_lines(text):
    """The lines of a file with each code block made empty and each code span removed (the line
    numbers stay), so that `#fff` or an example in a code span is not taken as a pointer."""
    out, fence = [], None
    for line in text.replace("\r\n", "\n").split("\n"):
        m = re.match(r"\s*(`{3,}|~{3,})", line)
        if fence:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
                fence = None
            out.append("")
        elif m:
            fence = m.group(1)
            out.append("")
        else:
            out.append(re.sub(r"`[^`\n]*`", "", line))
    return out


def house_problems(text):
    """What the house rules do not permit in a file, as (key, source line, (text to show, line number or 0)). The key starts
    with the type of the problem; with the source line it says which problems are "the same" when the
    changed file is compared with the file at HEAD (see added)."""
    lines, found = plain_lines(text), []
    for n, line in enumerate(lines):
        for m in DATED_LABEL.finditer(line):
            label = re.sub(r"\s+", " ", m.group(0))
            found.append((("label", label), line.strip(), (label, n + 1)))
    starts = [n for n, line in enumerate(lines) if OPEN_HEADING.match(line)]
    if len(starts) > 1:
        found.append((("open-lists",), "", (f"{len(starts)} Open lists (lines {', '.join(str(n + 1) for n in starts)})", starts[1] + 1)))
    in_open = set()     # the lines of the items of an Open list, where an item may name its open issue
    for i, start in enumerate(starts):
        item, bad = False, None
        for n in range(start + 1, starts[i + 1] if i + 1 < len(starts) else len(lines)):
            line = lines[n]
            if LIST_ITEM.match(line) and not HEADING.match(line):
                item = True
                in_open.add(n)
            elif line.strip() and item and line[:1] in " \t":    # a continued line of an item
                in_open.add(n)
            elif line.strip():
                bad = bad if bad is not None else n
                item = False
        if bad is not None and i == len(starts) - 1:
            found.append((("open-not-last",), lines[bad].strip(), (f"line {bad + 1}", bad + 1)))
    for n, line in enumerate(lines):
        if n in in_open:
            continue
        for m in POINTER.finditer(line):
            found.append((("pointer", m.group(1) or m.group(2)), line.strip(), (m.group(0).rstrip(".,;:")[:90], n + 1)))
    return found


def house_added(text, before, enabled):
    """(the house-rule problems that text adds to before, as (kind, text to show, line number), the
    number that it keeps). Only the rules in `enabled` are examined."""
    def items(t):
        return [(k, src, (k[0],) + v) for k, src, v in house_problems(t) if HOUSE_OF[k[0]] in enabled]
    new = items(text)
    out = added(new, [(k, src, None) for k, src, _ in items(before or "")])
    return out, len(new) - len(out)


# ---------- a file of the config after an Edit or a Write ----------

def file_errors(rules, text, before):
    """(the errors that text adds to before, the number of errors that it keeps, problem). before is
    None for a new file."""
    errors, problem = ste_errors(rules, text)
    if problem or not errors or before is None:
        return errors, 0, problem
    new = added(ste_items(errors), ste_items(ste_errors(rules, before)[0]))
    return new, len(errors) - len(new), None


def file_length(rules, group, text, before):
    """(the line about the length of a file, True when the file is longer than the hook permits).
    (None, False) when the group of the file has no limit. The count is the one of a record: code
    blocks, block quotes, and HTML comments have no words. A file that was longer than the limit at
    HEAD can keep that length (before is None for a new file); a change cannot make it longer."""
    if group.limit is None:
        return None, False
    n = words(clean(text))
    allowed = group.limit if before is None else max(group.limit, words(clean(before)))
    line = f"Length: {n} words. The limit of this file is {group.limit}"
    if n > allowed:
        return (line + (f", and the file had {allowed} at HEAD" if allowed > group.limit else "")
                + f" ({rules.file}). Make the text shorter: give each fact one time, and point to its home."), True
    return line + (f", and the file had {allowed} at HEAD. This change did not make it longer." if n > group.limit else "."), False


def note(msg):
    json.dump({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": msg}}, sys.stdout)


def post_edit(data):
    path = (data.get("tool_input") or {}).get("file_path", "")
    if not path or not os.path.isfile(path):
        return
    f = pathlib.Path(os.path.realpath(path))
    repo = repo_at(f.parent)
    if not repo:
        return
    root = pathlib.Path(os.path.realpath(repo.here))
    rel = f.relative_to(root).as_posix()
    try:
        rules = rules_of(repo, root)
    except ConfigError as e:
        return note(f"sternly: the config is not correct, so {rel} was not examined. {e}. Tell the user.")
    group = rules.group_of(rel) if rules else None
    if not group:
        return
    text = f.read_text(errors="replace")
    before = git_out("-C", str(root), "show", f"HEAD:{rel}")      # None: a new file
    if text == before:
        return
    errors, kept, problem = file_errors(rules, text, before)
    if problem:
        lines = [f"STE: {problem}. Tell the user."]
    elif errors:
        lines = [f"STE: {len(errors)} error(s) from the checker that this change adds. Correct each one"
                 + (": `git commit` stops while the file has them" if group.mode == "block" else "")
                 + f" ({config_note(rules)})."]
        lines += [f"  line {e['line']}, in “{e['src'][:70]}{'…' if len(e['src']) > 70 else ''}”: {e['msg'][:230]}"
                  for e in errors[:MAX_SHOWN]]
        if len(errors) > MAX_SHOWN:
            lines.append(f"  … and {len(errors) - MAX_SHOWN} more")
    else:
        lines = ["STE: this change adds no error from the checker."]
    if kept:
        lines.append(f"The file had {kept} error(s) at HEAD. This change did not add them.")
    length, long = file_length(rules, group, text, before)
    if length:
        lines.append(length + (" `git commit` stops while the file is longer than that." if long and group.mode == "block" else ""))
    if group.house:
        new, house_kept = house_added(text, before, group.house)
        by_kind = collections.defaultdict(list)
        for kind, shown, _ in new:
            by_kind[kind].append(shown)
        if new:
            lines.append(f"Rules: {len(new)} error(s) that this change adds. Correct each one:")
            lines += ["  " + HOUSE_TEXT[kind].format(", ".join(shown[:MAX_SHOWN]) + (" …" if len(shown) > MAX_SHOWN else ""))
                      for kind, shown in by_kind.items()]
        else:
            lines.append(f"Rules: this change adds no error of the rules of this file ({', '.join(group.house)}).")
        if house_kept:
            lines.append(f"The file had {house_kept} such item(s) at HEAD. This change did not add them.")
    note(f"sternly: {rel} after this change. " + "\n".join(lines)
         + "\nNo error does not prove STE: the checker does not know the meaning of a word in a sentence.")


# ---------- the files of a commit ----------

def commits(cmd, cwd):
    """(for each `git commit` of this command line: its directory, its arguments, its simple command;
    a Context to read a message with). Arguments None: the hook cannot read the command line.
    The directories in which this command line runs `git commit` (`git -C <dir> commit`, where
    <dir> may have a variable that assignments can resolve). The cwd when a directory is unknown."""
    if not re.search(r"\bgit\b[\s\S]*\bcommit\b", cmd):
        return [], None
    text, heredocs = lift_heredocs(cmd)
    try:
        flat = plain(text)
        scanned = scan(flat)
    except ValueError:
        return [(cwd, None, None)], None
    variables, found = None, []
    for i, (seg, *_) in enumerate(scanned):
        ws, _ = words_of(seg)
        k = next((n for n, w in enumerate(ws) if not ASSIGNMENT.fullmatch(w)), None)
        if k is None or os.path.basename(ws[k]) != "git" or "commit" not in ws:
            continue
        d, n = cwd, k + 1
        while n < len(ws):
            a = ws[n]
            if a == "-C" and n + 1 < len(ws):
                if variables is None:
                    variables = assignments(scanned, flat)
                v = expand(ws[n + 1], variables, i)
                if UNRESOLVED.search(v) or d is None:
                    d = None
                else:
                    d = os.path.join(d, os.path.expanduser(restore(v)))
                n += 2
            elif a in ("-c", "--git-dir", "--work-tree", "--namespace", "--config-env"):
                d = d if a in ("-c", "--config-env") else None
                n += 2
            elif a.startswith("-"):
                d = None if a.startswith(("--git-dir=", "--work-tree=")) else d
                n += 1
            else:
                break
        if n < len(ws) and ws[n] == "commit":
            found.append((d or cwd, ws[n + 1:], seg))
    if variables is None:
        variables = assignments(scanned, flat)
    return found, Context(cwd, heredocs, [x[0] for x in scanned], variables)


TRAILER = re.compile(r"^[A-Za-z][A-Za-z-]*-[Bb]y:\s.*$", re.M)      # Co-Authored-By, Signed-off-by


def commit_message(args, ctx, seg):
    """The message that the arguments of `git commit` give (-m, --message, -F, --file), or None."""
    parts, i = [], 0
    while i < len(args) and args[i] != "--":
        a, nxt = args[i], args[i + 1] if i + 1 < len(args) else None
        if a == "--message" or re.fullmatch(r"-[A-Za-z]*m", a):
            parts.append(ctx.literal(nxt))
            i += 1
        elif a.startswith("--message="):
            parts.append(ctx.literal(a.split("=", 1)[1]))
        elif a in ("-F", "--file"):
            parts.append(ctx.from_file(nxt, args, seg))
            i += 1
        elif a.startswith("--file="):
            parts.append(ctx.from_file(a.split("=", 1)[1], args, seg))
        i += 1
    return "\n\n".join(parts) if parts else None


def message_problems(rules, text):
    """The STE errors of a commit message, as lines of text. Trailer lines are not examined."""
    errors, problem = ste_errors(rules, clean(TRAILER.sub("", text)))
    return [f"  STE: {problem}. Stop and tell the user."] if problem else show_errors(errors)


def commit_problems(d):
    """For each file of the config that differs from HEAD in the worktree of d (working tree, staged or
    not): the errors that its change adds, as lines of text. Empty when the hook does not guard d.
    ConfigError when the config is not correct."""
    repo = repo_at(d)
    if not repo:
        return []
    root = repo.here
    rules = rules_of(repo, root)
    if not rules or not rules.groups:
        return []
    status = git_out("-C", str(root), "status", "--porcelain", "-z", "--untracked-files=all")
    out, entries, n = [], (status or "").split("\0"), 0
    while n < len(entries):
        e, n = entries[n], n + 1
        if len(e) < 4:
            continue
        rel, orig = e[3:], e[3:]
        if e[0] in "RC" and n < len(entries):
            orig, n = entries[n], n + 1
        f = root / rel
        group = rules.group_of(rel)
        if not group or group.mode != "block" or not f.is_file():
            continue
        text = f.read_text(errors="replace")
        before = git_out("-C", str(root), "show", f"HEAD:{orig}")     # None: a new file
        if text == before:
            continue
        errors, _, problem = file_errors(rules, text, before)
        if problem:
            out.append(f"  {rel}: STE: {problem}. Stop and tell the user.")
        for e in errors[:MAX_SHOWN]:
            out.append(f"  {rel} line {e['line']}, in “{e['src'][:70]}{'…' if len(e['src']) > 70 else ''}”: {e['msg'][:230]}")
        if len(errors) > MAX_SHOWN:
            out.append(f"  {rel}: … and {len(errors) - MAX_SHOWN} more")
        for kind, shown, line in house_added(text, before, group.house)[0][:MAX_SHOWN]:
            out.append(f"  {rel} line {line}: " + HOUSE_TEXT[kind].format(shown))
        length, long = file_length(rules, group, text, before)
        if long:
            out.append(f"  {rel}: {length}")
    if out:
        out.append(f"  ({config_note(rules)})")
    return out


def commit_check(cmd, cwd):
    found, ctx = commits(cmd, cwd)
    for d in sorted({d for d, _, _ in found}):
        try:
            problems = commit_problems(d)
        except ConfigError as e:
            deny(f"sternly: git did not commit: the config is not correct. {e}. Stop and tell the user.")
        if problems:
            deny("sternly: git did not commit. A change adds an error that the file did not have at HEAD:\n" + "\n".join(problems)
                 + "\nCorrect the text, then commit again. A file may keep an error that it had at HEAD.")
    for d, args, seg in found:
        repo = repo_at(d)
        try:
            rules = rules_of(repo, repo.here) if repo and args is not None else None
        except ConfigError:
            continue
        if not rules or not rules.commit_messages:
            continue
        try:
            text = commit_message(args, ctx, seg)
        except Unreadable as e:
            deny(f"sternly: git did not commit: this hook cannot read the commit message ({e}). Write the message to a "
                 "file with the Write tool, in a step before this one, then use `git commit -F <absolute path>`.")
        lines = message_problems(rules, text) if text else []
        if lines:
            deny(f"sternly: git did not commit. The commit message has an error from the STE checker ({config_note(rules)}):\n"
                 + "\n".join(lines) + "\nCorrect the message, then commit again.")


# ---------- plain git hooks, for a commit that Claude Code does not make ----------

def git_hook(name, args):
    """git-pre-commit and git-commit-msg <file> are the work of the two git hooks: they print the
    errors and give exit code 1. install-git-hook writes the two hook files of the repo. In a hook
    file that is there, it replaces only a STErnly line that has a different path of the plugin."""
    cwd = os.getcwd()
    repo = repo_at(cwd)
    try:
        rules = rules_of(repo, repo.here) if repo else None
    except ConfigError as e:
        print(f"sternly: the config is not correct. {e}", file=sys.stderr)
        return 1
    if name == "git-pre-commit":
        problems = commit_problems(cwd)
        if problems:
            print("sternly: a change adds an error that the file did not have at HEAD:\n" + "\n".join(problems), file=sys.stderr)
        return 1 if problems else 0
    if name == "git-commit-msg":
        if not rules or not rules.commit_messages or not args:
            return 0
        text = pathlib.Path(args[0]).read_text(errors="replace")
        lines = message_problems(rules, "\n".join(l for l in text.split("\n") if not l.startswith("#")))
        if lines:
            print("sternly: the commit message has an error from the STE checker:\n" + "\n".join(lines), file=sys.stderr)
        return 1 if lines else 0
    if not rules:
        print(f"sternly: this directory is not in a git repo that has a {CONFIG}", file=sys.stderr)
        return 1
    hooks = pathlib.Path((git_out("-C", cwd, "rev-parse", "--path-format=absolute", "--git-path", "hooks") or "").strip())
    me = HERE / "guard.py"
    for hook, work in (("pre-commit", "git-pre-commit"), ("commit-msg", 'git-commit-msg "$1"')):
        line, f = f'python3 "{me}" {work} || exit 1', hooks / hook
        if not f.exists():
            hooks.mkdir(parents=True, exist_ok=True)
            f.write_text(f"#!/bin/sh\n# STErnly: the STE check, for a commit that Claude Code does not make.\n{line}\n")
            f.chmod(0o755)
            print(f"wrote {f}")
            continue
        # A line that this command wrote, with the path that the plugin had at that time.
        own = re.compile(r'([ \t]*)python3 "[^"]*guard\.py" ' + re.escape(work) + r" \|\| exit 1")
        text, kept, n = f.read_text(errors="surrogateescape"), [], 0
        for l in text.split("\n"):
            m = own.fullmatch(l)
            if m:
                n += 1
                if n > 1:
                    continue
                l = m.group(1) + line
            kept.append(l)
        if "\n".join(kept) != text:
            f.write_text("\n".join(kept), errors="surrogateescape")
            print(f"replaced the STErnly line of {f}")
        elif str(me) in text:
            print(f"{f} has the STErnly line already")
        else:
            print(f"{f} is there already and was not changed. Add this line to it:\n  {line}")
    return 0


USAGE = "usage: guard.py check <pr-body|issue-body|comment|closing|file> <file>"


def check_file(file):
    """By hand: each problem of one Markdown file of a repo, as the hook finds it, also a problem that
    the file had at HEAD (the hook stops only a problem that a change adds). It prints the number of
    words and the limit of the group of the file. The exit code is 0 when the file has no problem."""
    if not os.path.isfile(file):
        sys.exit(f"sternly: the file is not there ({file})")
    f = pathlib.Path(os.path.realpath(file))
    repo = repo_at(f.parent)
    root = pathlib.Path(os.path.realpath(repo.here)) if repo else None
    try:
        rules = rules_of(repo, root) if repo else None
    except ConfigError as e:
        sys.exit(f"sternly: the config is not correct. {e}")
    if not rules:
        sys.exit(f"sternly: this file is not in a git repo that has a {CONFIG}")
    rel = f.relative_to(root).as_posix()
    group, text = rules.group_of(rel), f.read_text(errors="replace")
    errors, problem = ste_errors(rules, text)
    if problem:
        sys.exit(f"sternly: {problem}")
    problems = []
    if errors:
        problems.append(f"- STE: {len(errors)} error(s) from the checker ({config_note(rules)}). "
                        f"`sternly lint {file} --brief` gives each one with its line:")
        problems += show_errors(errors)
    house = [(k[0], shown, line) for k, _, (shown, line) in house_problems(text) if group and HOUSE_OF[k[0]] in group.house]
    if house:
        problems.append(f"- Rules: {len(house)} item(s) that the rules of this file do not permit ({', '.join(group.house)}):")
        problems += [f"  line {line}: " + HOUSE_TEXT[kind].format(shown) for kind, shown, line in house[:MAX_SHOWN]]
        if len(house) > MAX_SHOWN:
            problems.append(f"  … and {len(house) - MAX_SHOWN} more")
    n, limit = words(clean(text)), group.limit if group else None
    size = f"{n} words, " + (f"the limit is {limit}" if limit else "no limit")
    if limit and n > limit:
        problems.append(f"- Length: {n} words. The limit of this file is {limit} ({rules.file}). "
                        "Make the text shorter: give each fact one time, and point to its home.")
    if problems:
        print(f"{rel}: {len(errors)} STE error(s), {size}.\n" + "\n".join(problems))
    else:
        print(f"OK: {rel} has no error ({size}, 0 STE errors).")
    if not group:
        print(f'No item of "files" in {rules.file} has this path: the hook does not examine this file.')
    sys.exit(1 if problems else 0)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "check":     # by hand, not a hook event: do not wait for one on stdin
        if len(sys.argv) != 4 or sys.argv[2] not in tuple(NAMES) + ("file",):
            sys.exit(USAGE)
        kind, file = sys.argv[2], sys.argv[3]
        if kind == "file":
            check_file(file)
        repo = repo_at(os.getcwd())
        try:
            rules = rules_of(repo, term_root(repo, os.getcwd(), file)) if repo else None
        except ConfigError as e:
            sys.exit(f"sternly: the config is not correct. {e}")
        if not rules:
            sys.exit(f"sternly: this directory is not in a git repo that has a {CONFIG}")
        body = pathlib.Path(file).read_text(errors="replace")
        problems = check_record(rules, kind, body)
        print("\n".join(problems) if problems else f"OK: this {NAMES[kind]} can go ({words(clean(body))} words, 0 STE errors).")
        sys.exit(1 if problems else 0)
    if len(sys.argv) > 1 and sys.argv[1] in ("git-pre-commit", "git-commit-msg", "install-git-hook"):
        sys.exit(git_hook(sys.argv[1], sys.argv[2:]))
    data = json.load(sys.stdin)
    event, tool = data.get("hook_event_name"), data.get("tool_name")
    if event == "PreToolUse" and tool == "Bash":
        pre_bash(data)
    elif event == "PostToolUse" and tool in ("Edit", "Write", "MultiEdit"):
        post_edit(data)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:  # a bug here must not stop the user's work
        print(f"sternly: internal error, the call was not examined: {e!r}", file=sys.stderr)
        sys.exit(1)
