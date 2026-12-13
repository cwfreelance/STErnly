#!/usr/bin/env python3
"""Tests for the hook and the command line. Run: python3 tests/run_tests.py

The tests need git and Python only. They use the small dictionary of fixture.py (not the dictionary of
the standard), a `gh` that reads records from a file, and git repos in a temporary folder. They send
nothing to GitHub. Each case gives one hook event to hooks/sternly-hook.sh and compares the decision.
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "sternly"))
import fixture  # noqa: E402
import guard  # noqa: E402

HOOK = str(ROOT / "hooks" / "sternly-hook.sh")
CLI = str(ROOT / "bin" / "sternly")
R = "example/demo"

tmp = pathlib.Path(tempfile.mkdtemp(prefix="sternly-test-")).resolve()
F = tmp / "files"           # body files
LINK = tmp / "link"         # a second path to the same folder
OUTSIDE = tmp / "outside"   # a directory that is in no git repo
for d in (F, OUTSIDE, tmp / "home"):
    d.mkdir()
LINK.symlink_to(F)

GOOD = "The API has a new endpoint. The test `api.test.ts` shows the result."
BAD = "The API now has a new endpoint."          # "now" is not approved in the test dictionary
PARA = " ".join(["The API has a new endpoint."] * 5)
LONG = "\n\n".join([PARA] * 6)  # 180 words, no STE error

(F / "good.md").write_text(GOOD + "\n")
(F / "bad.md").write_text(BAD + "\n")
(F / "long.md").write_text(LONG + "\n")
(F / "long-pr.md").write_text("\n\n".join([PARA] * 14) + "\n")  # 420 words
(F / "skipped.md").write_text(GOOD + "\n\n```\nnow in code\n```\n\n> now in a quote\n\n\U0001F916 Generated with [Claude Code](https://claude.com/claude-code)\n")
(F / "good.json").write_text(json.dumps({"body": GOOD}))
(F / "bad.json").write_text(json.dumps({"body": BAD}))
(F / "labels.json").write_text(json.dumps({"labels": ["x"]}))
(F / "latin1.md").write_bytes(b"\xff\xfe The API now has it.\n")
(F / "reuse.md").write_text(GOOD + "\n")
(F / "levels.md").write_text(BAD + "\n\nIt's good.\n")
(F / "spec600.md").write_text("\n\n".join([PARA] * 20) + "\n")    # 600 words, no STE error
(F / "spec3600.md").write_text("\n\n".join([PARA] * 120) + "\n")  # longer than each live body below

# The records that the `gh` of the tests gives. Issue 31 is longer than its limit and has two "now"
# errors. Issue 30 is short and has two "swap" errors and one passive. Issue 58 is a spec.
LIVE31 = "\n\n".join([PARA] * 17) + "\n\n- [x] The export is now here.\n\nThey must be short, and the test now shows it.\n"
SWAP_AT = "- The user selected the larger type."
LIVE30 = ("The tests swap the images at the start.\n\n" + SWAP_AT + "\n- The tests swap the images at the end.\n\n"
          "This must be settled before the release.\n")
GH_DATA = fixture.write_fake_gh(tmp / "bin", {
    f"repos/{R}/issues/31": {"title": "The export", "body": LIVE31},
    f"repos/{R}/issues/30": {"title": "Images", "body": LIVE30},
    f"repos/{R}/issues/58": {"title": "Spec: the new export", "body": PARA},
})
(F / "edit-tick.json").write_text(json.dumps({"body": LIVE31.replace("- [x] The export", "- [ ] The export")}))
(F / "edit-bad.json").write_text(json.dumps({"body": LIVE31 + "\nThis line is now here.\n"}))
(F / "edit-good.md").write_text(LIVE31 + "\nThis line is new.\n")
(F / "edit-word.json").write_text(json.dumps({"body": LIVE31.replace("They must be short", "They must be good")}))
(F / "edit30-para.md").write_text(LIVE30 + "\n" + " ".join(["The API has a new endpoint."] * 10) + "\n")
(F / "edit30-line.md").write_text(LIVE30 + "\nThe API has a new endpoint.\n")
(F / "edit30-phrase.md").write_text(LIVE30.replace("This must be settled", "This must be done"))
(F / "edit30-swap.md").write_text(LIVE30.replace(SWAP_AT, "- The tests swap the two images in each run.\n" + SWAP_AT))

fixture.write_dictionary(tmp / "dictionary.json")
ENV = dict(os.environ, PATH=f"{tmp / 'bin'}{os.pathsep}{os.environ['PATH']}", FAKE_GH_DATA=str(GH_DATA),
           STERNLY_DICTIONARY=str(tmp / "dictionary.json"), STERNLY_REPOS=str(tmp / "repos.json"), HOME=str(tmp / "home"))
GIT = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]

FULL = {"terms": ["docs/terms.tsv"], "glossary": ["GLOSSARY.md"], "files": ["docs/adr/*.md"],
        "records": {"limits": {"pr-body": 300, "issue-body": 400, "comment": 120},
                    "closing-comment-lines": 1, "unlimited-title-prefixes": ["Spec:"]}}
OLD = "# Ledger recovery\n\nAcme reads a Ledger.\n\nAcme now reads a Ledger each day.\n"     # one error at HEAD
CLEAN = "# Ledger recovery\n\nAcme reads a Ledger each day.\n"
A5, A12, A13 = "docs/adr/0005-ledger-recovery.md", "docs/adr/0012-clean.md", "docs/adr/0013-new.md"


def git(d, *args):
    subprocess.run(["git", "-C", str(d)] + GIT + list(args), check=True, capture_output=True)


def make_repo(name, config, slug=None):
    """A git repo with one commit: a config (None: no config file, a text: that text), a term list, a
    glossary, and two files in docs/adr."""
    d = tmp / name
    (d / "docs/adr").mkdir(parents=True)
    if config is not None:
        (d / ".sternly.json").write_text(config if isinstance(config, str) else json.dumps(config))
    (d / "docs/terms.tsv").write_text("# term<TAB>category<TAB>note\nAPI\tTN rule 1.5 category 19\tinterface\n"
                                      "endpoint\tTN rule 1.5 category 19\tURL of an API\n")
    (d / "GLOSSARY.md").write_text("**Acme**: the company.\n\n**Ledger**: a list of records.\n")
    (d / A5).write_text(OLD)
    (d / A12).write_text(CLEAN)
    (d / "README.md").write_text("x\n")
    git(d, "init", "-q")
    git(d, "remote", "add", "origin", f"https://github.com/{slug or 'example/' + name}.git")
    git(d, "add", ".")
    git(d, "commit", "-q", "-m", "x")
    return str(d)


MAIN = make_repo("demo", FULL)
git(MAIN, "remote", "add", "upstream", "git@github.com:Example/Upstream.git")
(tmp / "repos.json").write_text(json.dumps({R: MAIN}))
NOTE = f"the hook read {MAIN}/.sternly.json"
OUT = str(OUTSIDE)

failed = total = 0


def run(event, tool, tool_input, cwd, env=None):
    p = subprocess.run([HOOK], input=json.dumps({"hook_event_name": event, "tool_name": tool,
                                                 "tool_input": tool_input, "cwd": cwd}),
                       capture_output=True, text=True, env=env or ENV)
    out = json.loads(p.stdout) if p.stdout.strip() else {}
    hs = out.get("hookSpecificOutput", {})
    return p.returncode, hs.get("permissionDecision", "allow"), hs.get("permissionDecisionReason") or hs.get("additionalContext") or p.stderr


def matches(reason, needle, absent=()):
    needles = [] if needle is None else [needle] if isinstance(needle, str) else needle
    return all(n in (reason or "") for n in needles) and not any(a in (reason or "") for a in absent)


def report(ok, name, detail=""):
    global failed, total
    total += 1
    failed += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f"\n      {detail}"))


def bash_cases(cases, env=None):
    for name, cmd, cwd, want, needle, *absent in cases:
        code, got, reason = run("PreToolUse", "Bash", {"command": cmd}, cwd, env)
        ok = got == want and matches(reason, needle, *absent) and code == 0
        report(ok, f"{name}: {got}", f"(wanted {want}, exit {code}) {reason!r}")


CASES = [
    # name, command, cwd, expected decision, text (or list of texts) that the reason must contain,
    # and optionally a list of texts that it must not contain
    ("not gh", "ls -la", MAIN, "allow", None),
    ("gh read", f"gh pr view 32 -R {R} --json body", MAIN, "allow", None),
    ("api read", f"gh api repos/{R}/issues/31 --jq .body", MAIN, "allow", None),
    ("api delete", f"gh api -X DELETE repos/{R}/issues/comments/123", MAIN, "allow", None),
    ("comment good inline", f'gh issue comment 31 -R {R} --body "{GOOD.replace("`", "")}"', MAIN, "allow", None),
    ("comment bad inline", f'gh issue comment 31 -R {R} --body "{BAD}"', MAIN, "deny", "“now” is not approved"),
    ("comment backtick inline", f'gh issue comment 31 -R {R} --body "{GOOD}"', MAIN, "deny", "cannot read"),
    ("comment long", f"gh issue comment 31 -R {R} --body-file {F}/long.md", MAIN, "deny",
     ["180 words. The comment limit is 120", f"({MAIN}/.sternly.json)", "its title starts with `Spec:`"]),
    ("a variable before gh does not lift the limit", f"STERNLY=off gh issue comment 31 -R {R} --body-file {F}/long.md", MAIN, "deny", "180 words"),
    ("unlimited: 600 words, title Spec:", f'gh issue create -R {R} --title "Spec: x" --body-file {F}/spec600.md', MAIN, "allow", None),
    ("unlimited: 600 words, title x", f"gh issue create -R {R} --title x --body-file {F}/spec600.md", MAIN, "deny", "600 words. The issue body limit is 400"),
    ("unlimited: 600 words, -t Spec:", f"gh issue create -R {R} -t 'Spec: x' --body-file {F}/spec600.md", MAIN, "allow", None),
    ("unlimited: the STE check stays", f'gh issue create -R {R} --title "Spec: x" --body-file {F}/bad.md', MAIN, "deny", "STE"),
    ("unlimited: a PR with the title Spec: has a limit", f'gh pr create -R {R} --title "Spec: x" --body-file {F}/spec600.md', MAIN, "deny", "600 words"),
    ("unlimited: edit, the live title starts with Spec:", f"gh issue edit 58 -R {R} --body-file {F}/spec3600.md", MAIN, "allow", None),
    ("unlimited: edit, the live title does not", f"gh issue edit 30 -R {R} --body-file {F}/spec3600.md", MAIN, "deny", "3600 words"),
    ("unlimited: edit, --title Spec: on a different issue", f'gh issue edit 30 -R {R} --title "Spec: x" --body-file {F}/spec3600.md', MAIN, "allow", None),
    ("a repo that the hook does not know", f'gh issue comment 5 -R other/repo --body "{BAD}"', MAIN, "allow", None),
    ("a directory in no repo, no -R", f'gh issue comment 5 --body "{BAD}"', OUT, "allow", None),
    ("registry: GH_REPO prefix", f'GH_REPO={R} gh issue comment 5 --body "{BAD}"', OUT, "deny", "STE"),
    ("a second remote of the repo", f'gh issue comment 5 -R example/upstream --body "{BAD}"', MAIN, "deny", "STE"),
    ("this repo by cwd", f'gh pr comment 32 --body "{BAD}"', MAIN, "deny", "STE"),
    ("this repo by cwd, in a subdirectory", f'gh pr comment 32 --body "{BAD}"', MAIN + "/docs", "deny", "STE"),
    ("body file good", f"gh pr create -R {R} --title x --body-file {F}/good.md", MAIN, "allow", None),
    ("body file bad", f"gh pr create -R {R} --title x --body-file {F}/bad.md", MAIN, "deny", "STE"),
    ("body file with variable", f'gh pr create -R {R} --title x --body-file "$SP/x.md"', MAIN, "deny", "shell variable"),
    ("body file missing", f"gh pr create -R {R} --title x --body-file {F}/nope.md", MAIN, "deny", "not there yet"),
    ("pr body long", f"gh pr create -R {R} --title x --body-file {F}/long-pr.md", MAIN, "deny", "420 words. The PR body limit is 300"),
    ("issue body 180 words", f"gh issue create -R {R} --title x --body-file {F}/long.md", MAIN, "allow", None),
    ("code, quote, attribution skipped", f"gh pr create -R {R} --title x --body-file {F}/skipped.md", MAIN, "allow", None),
    ("heredoc in --body, bad", f"gh pr create -R {R} --title x --body \"$(cat <<'EOF'\n{BAD}\nEOF\n)\"", MAIN, "deny", "STE"),
    ("heredoc in --body, contraction", f"gh pr create -R {R} --title x --body \"$(cat <<'EOF'\n{GOOD}\nIt's good.\nEOF\n)\"", MAIN, "deny", "contraction"),
    ("heredoc in --body, clean", f"gh pr create -R {R} --title x --body \"$(cat <<'EOF'\n{GOOD}\nEOF\n)\"", MAIN, "allow", None),
    ("heredoc on stdin, bad", f"gh issue comment 31 -R {R} --body-file - <<'EOF'\n{BAD}\nEOF", MAIN, "deny", "STE"),
    ("pipe on stdin", f"cat x | gh issue comment 31 -R {R} --body-file -", MAIN, "deny", "pipe"),
    ("chained", f"git push && gh pr create -R {R} --title x --body-file {F}/bad.md", MAIN, "deny", "STE"),
    ("two commands, second bad", f"gh pr view 32 -R {R}\ngh pr comment 32 -R {R} --body-file {F}/bad.md", MAIN, "deny", "STE"),
    ("merge message is not a record", f'gh pr merge 32 -R {R} --squash --body "{BAD}"', MAIN, "allow", None),
    ("close, one line", f'gh issue close 31 -R {R} --comment "PR #32, merge commit 1468625, CI green."', MAIN, "allow", None),
    ("close, two lines", f"gh issue close 31 -R {R} --comment \"$(cat <<'EOF'\nPR #32.\nCI green.\nEOF\n)\"", MAIN, "deny", "1 line(s) at most. This one has 2 lines"),
    ("close, no comment", f"gh issue close 31 -R {R}", MAIN, "allow", None),
    ("pr review", f'gh pr review 32 -R {R} --comment --body "{BAD}"', MAIN, "deny", "STE"),
    ("api comment -f bad", f"gh api repos/{R}/issues/31/comments -f body='{BAD}'", MAIN, "deny", "STE"),
    ("api comment -F file bad", f"gh api repos/{R}/issues/31/comments -F body=@{F}/bad.md", MAIN, "deny", "STE"),
    ("api comment --input good", f"gh api repos/{R}/issues/31/comments --input {F}/good.json", MAIN, "allow", None),
    ("api comment --input bad", f"gh api -X POST repos/{R}/issues/31/comments --input {F}/bad.json", MAIN, "deny", "STE"),
    ("api other repo", f"gh api repos/other/repo/issues/31/comments -f body='{BAD}'", MAIN, "allow", None),
    ("api patch without body", f"gh api -X PATCH repos/{R}/issues/31 --input {F}/labels.json", MAIN, "allow", None),
    ("api graphql", "gh api graphql -f query='mutation { now }'", MAIN, "allow", None),
    ("edit: tick a box on an old long body", f"gh api -X PATCH repos/{R}/issues/31 --input {F}/edit-tick.json", MAIN, "allow", None),
    ("edit: a new bad line on an old body", f"gh api -X PATCH repos/{R}/issues/31 --input {F}/edit-bad.json", MAIN, "deny", "this change adds"),
    ("edit: a new good line makes an old long body longer", f"gh issue edit 31 -R {R} --body-file {F}/edit-good.md", MAIN, "deny", "before this change"),
    ("quotes the hook cannot read", f'gh issue comment 31 -R {R} --body "it\'s', MAIN, "deny", "cannot read"),
    ("unreadable quotes, read only", f'gh issue view 31 -R {R} --jq "it\'s', MAIN, "allow", None),
    ("-R before the subcommand", f'gh issue -R {R} comment 31 --body "{BAD}"', OUT, "deny", "STE"),
    ("--repo before the group", f'gh --repo {R} issue comment 31 --body "{BAD}"', OUT, "deny", "STE"),
    ("body file written in the same command", f"cat > {F}/reuse.md <<'EOF'\n{BAD}\nEOF\ngh issue comment 31 -R {R} --body-file {F}/reuse.md", MAIN, "deny", "also writes"),
    ("body file written by printf", f"printf x > {F}/reuse.md && gh issue comment 31 -R {R} --body-file {F}/reuse.md", MAIN, "deny", "also writes"),
    ("body file only tested", f"test -s {F}/reuse.md && gh issue comment 31 -R {R} --body-file {F}/reuse.md", MAIN, "allow", None),
    ("heredoc <<- with tabs", f"gh issue comment 31 -R {R} --body-file - <<-EOF\n\t{BAD}\n\tEOF", MAIN, "deny", "STE"),
    ("heredoc with no quotes and a backtick", f"gh issue comment 31 -R {R} --body-file - <<EOF\n{GOOD}\nEOF", MAIN, "deny", "no quotes around its delimiter"),
    ("comment line with an apostrophe, bad", f"# post the result (it's short)\ngh issue comment 31 -R {R} \\\n  --body \"{BAD}\"", MAIN, "deny", "STE"),
    ("comment line with an apostrophe, good", f"# post the result (it's short)\ngh issue comment 31 -R {R} \\\n  --body-file {F}/good.md", MAIN, "allow", None),
    ("issue reopen --comment", f'gh issue reopen 31 -R {R} --comment "{BAD}"', MAIN, "deny", "STE"),
    ("pr reopen -c", f'gh pr reopen 32 -R {R} -c "{BAD}"', MAIN, "deny", "STE"),
    ("process substitution", f"gh issue comment 31 -R {R} --body-file <(printf '%s' '{BAD}')", MAIN, "deny", "cannot read"),
    ("bash -c", f"bash -c 'gh issue comment 31 -R {R} --body \"{BAD}\"'", MAIN, "deny", "STE"),
    ("two body flags, gh uses the last", f'gh issue comment 31 -R {R} --body "The API has it." -b "{BAD}"', MAIN, "deny", "STE"),
    ("two repo flags, gh uses the last", f'gh issue comment 31 --repo other/x -R {R} --body "{BAD}"', OUT, "deny", "STE"),
    ("export GH_REPO", f'export GH_REPO={R}; gh issue comment 31 --body "{BAD}"', OUT, "deny", "STE"),
    ("pr create --fill", f"gh pr create -R {R} --fill", MAIN, "deny", "--fill"),
    ("api review PUT", f"gh api -X PUT repos/{R}/pulls/32/reviews/1 -f body='{BAD}'", MAIN, "deny", "STE"),
    ("api reply", f"gh api repos/{R}/pulls/32/comments/5/replies -f body='{BAD}'", MAIN, "deny", "STE"),
    ("api commit comment", f"gh api repos/{R}/commits/1468625/comments -f body='{BAD}'", MAIN, "deny", "STE"),
    ("edit: one word in an old line", f"gh api -X PATCH repos/{R}/issues/31 --input {F}/edit-word.json", MAIN, "allow", None),
    ("edit: a new line on a short old body", f"gh issue edit 30 -R {R} --body-file {F}/edit30-line.md", MAIN, "allow", None),
    ("edit: a new paragraph of 10 sentences", f"gh issue edit 30 -R {R} --body-file {F}/edit30-para.md", MAIN, "deny", "6.6"),
    ("fd redirect is not the PR number", f"gh pr edit -R {R} --body-file {F}/long-pr.md 4>/dev/null", MAIN, "deny", "420 words"),
    ("number before a redirect", f"gh issue edit 31 -R {R} --body-file {F}/edit-good.md > /dev/null", MAIN, "deny", "before this change"),
    ("body file that is not UTF-8", f"gh issue comment 31 -R {R} --body-file {F}/latin1.md", MAIN, "deny", "STE"),
    ("backtick in single quotes", f"gh issue comment 31 -R {R} --body '{GOOD}'", MAIN, "allow", None),
    ("gh text in a file heredoc", f"cat > {F}/notes.md <<'END-X'\ngh issue comment 31 -R {R} --body \"{BAD}\"\nEND-X", MAIN, "allow", None),
    ("echo of a gh command", f'echo gh issue comment 31 -R {R} --body "{BAD}"', MAIN, "allow", None),
    ("<< that is not a heredoc", f'echo "1 << 2"\ngh issue comment 31 -R {R} --body "{BAD}"', MAIN, "deny", "STE"),
    ("xargs", f'echo 31 | xargs -I{{}} gh issue comment {{}} -R {R} --body "{BAD}"', MAIN, "deny", "STE"),
    ("in a loop", f'for n in 30 31; do gh issue comment $n -R {R} --body "{BAD}"; done', MAIN, "deny", "STE"),
    ("timeout", f'timeout 30 gh issue comment 31 -R {R} --body "{BAD}"', MAIN, "deny", "STE"),
    ("nice -n", f'nice -n 5 gh issue comment 31 -R {R} --body "{BAD}"', MAIN, "deny", "STE"),
    ("find -exec", f'find . -maxdepth 0 -exec gh issue comment 31 -R {R} --body "{BAD}" \\;', MAIN, "deny", "STE"),
    ("bash -lc", f"bash -lc 'gh issue comment 31 -R {R} --body \"{BAD}\"'", MAIN, "deny", "STE"),
    ("command substitution in quotes", f"echo \"$(gh issue comment 31 -R {R} --body '{BAD}')\"", MAIN, "deny", "STE"),
    ("backticks", f"echo `gh issue comment 31 -R {R} --body '{BAD}'`", MAIN, "deny", "STE"),
    ("body file written through a link", f"echo x > {LINK}/reuse.md; gh issue comment 31 -R {R} --body-file {F}/reuse.md", MAIN, "deny", "also writes"),
    ("body file written by python", f"python3 -c \"open('{F}/reuse.md','w').write('x')\" && gh issue comment 31 -R {R} --body-file {F}/reuse.md", MAIN, "deny", "also writes"),
    ("body file copied from", f"cp {F}/good.md {F}/copy.md && gh issue comment 31 -R {R} --body-file {F}/good.md", MAIN, "allow", None),
    ("body file copied to", f"cp {F}/bad.md {F}/reuse.md && gh issue comment 31 -R {R} --body-file {F}/reuse.md", MAIN, "deny", "also writes"),
    ("body file read by sed", f"sed -n 1p {F}/good.md && gh issue comment 31 -R {R} --body-file {F}/good.md", MAIN, "allow", None),
    ("body file linted first", f"sternly lint {F}/good.md; gh issue comment 31 -R {R} --body-file {F}/good.md", MAIN, "allow", None),
    ("body file checked first", f"python3 /x/sternly/guard.py check comment {F}/good.md && gh issue comment 31 -R {R} --body-file {F}/good.md", MAIN, "allow", None),
    ("edit: a changed word in a phrase with an old error", f"gh issue edit 30 -R {R} --body-file {F}/edit30-phrase.md", MAIN, "allow", None),
    ("git commit that names gh", f'git commit -m x -- gh issue comment 31 -R {R} --body "{BAD}"', MAIN, "allow", None),
    # the error that a change adds is the one on the new line, and the refusal names the config
    ("edit: a new middle line with a word error that old lines have", f"gh issue edit 30 -R {R} --body-file {F}/edit30-swap.md", MAIN, "deny",
     ["1 error(s) from the checker that this change adds", "The tests swap the two images", "“swap” is not approved", NOTE], ["at the start"]),
    ("a refusal with no old record names the config", f"gh issue comment 31 -R {R} --body-file {F}/bad.md", MAIN, "deny", [NOTE]),
    # a variable in the path of the body file
    ("body file with a resolved variable, bad", f"S={F}; sternly lint $S/bad.md && gh issue comment 31 -R {R} --body-file $S/bad.md", MAIN, "deny", "STE"),
    ("body file with a resolved variable, good", f"S={F}; sternly lint $S/good.md && gh issue comment 31 -R {R} --body-file $S/good.md", MAIN, "allow", None),
    ("body file with ${S}, quoted", f'S="{F}"\ngh issue comment 31 -R {R} --body-file "${{S}}/good.md"', MAIN, "allow", None),
    ("body file with ${S}, bad", f"S={F}; gh issue comment 31 -R {R} --body-file ${{S}}/bad.md", MAIN, "deny", "STE"),
    ("body file with two resolved variables", f"S={F}; B=$S/bad.md; gh issue comment 31 -R {R} --body-file $B", MAIN, "deny", "STE"),
    ("api -F body=@ with a resolved variable", f"S={F}; gh api repos/{R}/issues/31/comments -F body=@$S/bad.md", MAIN, "deny", "STE"),
    ("assignment then &&", f"S={F} && gh issue comment 31 -R {R} --body-file $S/good.md", MAIN, "allow", None),
    ("reassigned variable", f"S={F}; S={F}; gh issue comment 31 -R {R} --body-file $S/good.md", MAIN, "deny", "cannot resolve"),
    ("reassigned after gh", f"S={F}; gh issue comment 31 -R {R} --body-file $S/good.md; S=/x", MAIN, "deny", "cannot resolve"),
    ("assignment from $(...)", f"S=$(pwd); gh issue comment 31 -R {R} --body-file $S/good.md", MAIN, "deny", "cannot resolve"),
    ("assignment from \"$(...)\"", f'S="$(pwd)/x"; gh issue comment 31 -R {R} --body-file $S/good.md', MAIN, "deny", "cannot resolve"),
    ("assignment from backticks", f"S=`pwd`; gh issue comment 31 -R {R} --body-file $S/good.md", MAIN, "deny", "cannot resolve"),
    ("assignment from an unknown variable", f"S=$HOME; gh issue comment 31 -R {R} --body-file $S/good.md", MAIN, "deny", "cannot resolve"),
    ("assignment in a subshell", f"(S={F}); gh issue comment 31 -R {R} --body-file $S/good.md", MAIN, "deny", "cannot resolve"),
    ("assignment in a condition", f"if true; then S={F}; fi; gh issue comment 31 -R {R} --body-file $S/good.md", MAIN, "deny", "cannot resolve"),
    ("assignment after ||", f"false || S={F}; gh issue comment 31 -R {R} --body-file $S/good.md", MAIN, "deny", "cannot resolve"),
    ("assignment in a loop", f"for x in 1; do S={F}; done; gh issue comment 31 -R {R} --body-file $S/good.md", MAIN, "deny", "cannot resolve"),
    ("export assignment", f"export S={F}; gh issue comment 31 -R {R} --body-file $S/good.md", MAIN, "deny", "cannot resolve"),
    ("env prefix of gh", f"S={F} gh issue comment 31 -R {R} --body-file $S/good.md", MAIN, "deny", "cannot resolve"),
    ("read into the variable", f"S={F}; read S < /dev/null; gh issue comment 31 -R {R} --body-file $S/good.md", MAIN, "deny", "cannot resolve"),
    ("eval in the command", f"S={F}; eval x=1; gh issue comment 31 -R {R} --body-file $S/good.md", MAIN, "deny", "cannot resolve"),
    ("${S:-default}", f"S={F}; gh issue comment 31 -R {R} --body-file ${{S:-/x}}/good.md", MAIN, "deny", "shell variable"),
    ("body file with a resolved variable, written by printf", f"S={F}; printf x > $S/reuse.md && gh issue comment 31 -R {R} --body-file $S/reuse.md", MAIN, "deny", "also writes"),
    ("body file with a resolved variable, written by a heredoc", f"S={F}\ncat > \"${{S}}/reuse.md\" <<'EOF'\n{GOOD}\nEOF\ngh issue comment 31 -R {R} --body-file $S/reuse.md", MAIN, "deny", "also writes"),
    ("body file with a resolved variable, written by python", f"S={F}; python3 -c \"open('$S/reuse.md','w').write('x')\" && gh issue comment 31 -R {R} --body-file $S/reuse.md", MAIN, "deny", "also writes"),
    ("inline body with a variable stays refused", f'T=x; gh issue comment 31 -R {R} --body "$T"', MAIN, "deny", "shell variable"),
]
bash_cases(CASES)
n_commands = total

# The config that the hook reads: the one of the worktree that holds the body file, else of the worktree of
# the PR's branch, else of the worktree of the shell, else of the main worktree. A second worktree of the repo,
# on its own branch, has a made-up term in its term list; the main worktree does not have it.
TERM_BODY = "The zorblex swap has a new endpoint.\n"     # without the row of the term: "“swap” is not approved"
wt, wt_branch = tmp / "term-wt", "term-branch"
git(MAIN, "worktree", "add", "-q", "-b", wt_branch, str(wt), "HEAD")
with open(wt / "docs/terms.tsv", "a") as f:
    f.write("zorblex swap\tTN rule 1.5 category 19\tmade-up term of the tests\n")
in_main = pathlib.Path(MAIN) / ".git" / "term-body.md"       # in the main worktree, and not a file of the repo
for f in (wt / "term-body.md", in_main, F / "term-body.md"):
    f.write_text(TERM_BODY)
(wt / "edit30-term.md").write_text(LIVE30 + "\n" + TERM_BODY)
MADE = '--title "x" --body-file'
bash_cases([
    ("config: the body file is in the worktree with the term", f"gh -R {R} pr create {MADE} {wt}/term-body.md", MAIN, "allow", None),
    ("config: the body file is in the main worktree", f"gh -R {R} pr create {MADE} {in_main}", MAIN, "deny", [NOTE, "“swap” is not approved"]),
    ("config: --head is the branch of the worktree", f"gh -R {R} pr create {MADE} {F}/term-body.md --head {wt_branch}", MAIN, "allow", None),
    ("config: -H owner:branch", f"gh -R {R} pr create {MADE} {F}/term-body.md -H example:{wt_branch}", MAIN, "allow", None),
    ("config: no --head, the shell is in the worktree", f"gh -R {R} pr create {MADE} {F}/term-body.md", str(wt), "allow", None),
    ("config: no --head, the shell is in the main worktree", f"gh -R {R} pr create {MADE} {F}/term-body.md", MAIN, "deny", [NOTE]),
    ("config: GitHub has no PR with the number", f"gh pr edit 999999 -R {R} --body-file {F}/term-body.md", MAIN, "deny", [NOTE]),
    ("config: the old body is read with the same term list", f"gh issue edit 30 -R {R} --body-file {wt}/edit30-term.md", MAIN, "allow", None),
])
git(MAIN, "worktree", "remove", "--force", str(wt))

# Other configs: each in its own repo.
NO_CFG = make_repo("nocfg", None)
MIN = make_repo("min", {})
OFF = make_repo("off", {"records": False, "files": ["**/*.md"]})
BAD_JSON = make_repo("badjson", "{")
BAD_KEY = make_repo("badkey", {"records": {"limits": {"ticket": 400}}})
NO_TERMS = make_repo("noterms", {"terms": "docs/none.tsv"})
ALL_HOUSE = ["no-dated-notes", "no-issue-pointers", "open-list-last"]
HOUSE = make_repo("house", {"terms": ["docs/terms.tsv"], "glossary": ["GLOSSARY.md"], "records": {"kinds": ["pr-body"]},
                            "files": [{"paths": "docs/adr/*.md", "rules": ALL_HOUSE},
                                      {"paths": ["docs/**/*.md"], "exclude": ["docs/archive/**"], "mode": "report"}]})
OLDH = CLEAN + "\n**Change 2026-11-07.** Acme reads a Ledger each hour. Source: PR #18.\n"     # at HEAD: a label, a pointer
OPEN = "\n## Open\n\n- Acme does not have a limit for a Ledger (issue #24).\n"
(pathlib.Path(HOUSE) / A5).write_text(OLDH)
git(HOUSE, "commit", "-q", "-am", "y")
BAD_MODE = make_repo("badmode", {"files": [{"paths": "docs/*.md", "mode": "stop"}]})
BAD_RULE = make_repo("badrule", {"files": [{"paths": "docs/*.md", "rules": ["no-fun"]}]})
# a key of a group that this version does not know: the config can be for a newer version
BAD_GROUP_KEY = make_repo("badgroupkey", {"files": [{"paths": "docs/*.md", "largest": 10}]})
# a key of rule-levels that is not a type of finding or a rule number: each caller of the config tells it
BAD_LEVEL_KEY = make_repo("badlevelkey", {"rule-levels": {"6.3": "check", "contractions": "off"}, "files": ["docs/adr/*.md"]})
LEVEL_KEY = ['"rule-levels": "contractions" is not a type of finding or a rule number', 'The nearest known key is "contraction"',
             "The types of finding: conjunction-that, contraction,"]
# "limit" of an item of `files`: the largest number of words in a file. At HEAD, the file A5 has 13 words and A12 has 8.
LIMIT = make_repo("limit", {"terms": ["docs/terms.tsv"], "glossary": ["GLOSSARY.md"],
                            "files": [{"paths": "docs/adr/*.md", "limit": 12}, {"paths": "docs/**/*.md", "mode": "report", "limit": 12}]})
BAD_LIMIT = make_repo("badlimit", {"files": [{"paths": "docs/*.md", "limit": 0}]})
LINE4, LINE6 = "\nAcme reads a Ledger.\n", "\nAcme reads a Ledger each hour.\n"       # 4 words, 6 words
NOTES15 = "Acme reads a Ledger each hour.\n\nAcme reads a Ledger each day. It is good.\n"
LONGER, SHORTER = "`git commit` stops while the file is longer than that.", "Make the text shorter"
bash_cases([
    ("kinds: a comment is not examined", f'gh pr comment 32 --body "{BAD}"', HOUSE, "allow", None),
    ("kinds: a closing comment is a comment", f'gh issue close 31 --comment "{BAD}"', HOUSE, "allow", None),
    ("kinds: a PR body is examined", f"gh pr create --title x --body-file {F}/bad.md", HOUSE, "deny", "STE"),
    ("no config: the hook does nothing", f'gh pr comment 32 --body "{BAD}"', NO_CFG, "allow", None),
    ("empty config: the STE check is on", f'gh pr comment 32 --body "{BAD}"', MIN, "deny", ["“now” is not approved", f"the hook read {MIN}/.sternly.json"]),
    ("empty config: no length limit", f"gh pr comment 32 --body-file {F}/spec600.md", MIN, "allow", None),
    ("empty config: a closing comment can have two lines", f"gh issue close 31 --comment \"$(cat <<'EOF'\nPR #32.\nCI green.\nEOF\n)\"", MIN, "allow", None),
    ("empty config: no term list, so API is not a claimed name", f'gh pr comment 32 --body "The API has a new endpoint."', MIN, "allow", None),
    ("records false: gh is not examined", f'gh pr comment 32 --body "{BAD}"', OFF, "allow", None),
    ("config that is not JSON", f'gh pr comment 32 --body "{GOOD.replace("`", "")}"', BAD_JSON, "deny", ["the config is not correct", "is not correct JSON", "tell the user"]),
    ("config with a wrong key", f'gh pr comment 32 --body "{GOOD.replace("`", "")}"', BAD_KEY, "deny", ["the config is not correct", "not correct: ticket"]),
    ("config with a key of rule-levels that is not known", f'gh pr comment 32 --body "{GOOD.replace("`", "")}"', BAD_LEVEL_KEY, "deny",
     ["the config is not correct", "tell the user"] + LEVEL_KEY),
    ("config names a term list that is not there", f'gh pr comment 32 --body "{GOOD.replace("`", "")}"', NO_TERMS, "deny", ["names a file that is not there", "docs/none.tsv", "tell the user"]),
])
bash_cases([
    ("no dictionary: the record does not go", f'gh pr comment 32 --body "{GOOD.replace("`", "")}"', MAIN, "deny",
     ["the dictionary is not there", "/sternly:setup", "sternly build-dictionary <PDF>", "Stop and tell the user"]),
], dict(ENV, STERNLY_DICTIONARY=str(tmp / "none.json")))
bash_cases([
    ("no registry: a record from a different directory is not examined", f'gh issue comment 5 -R {R} --body "{BAD}"', OUT, "allow", None),
], dict(ENV, STERNLY_REPOS=str(tmp / "none.json")))

# PostToolUse: a file that the `files` of the config name, after an Edit or a Write.
ADDS, NONE = "that this change adds", "this change adds no error"
FILE_CASES = [
    # name, repo, file, the new text, texts that the note must contain (None: no note), texts that it must not contain
    ("not changed: no note", MAIN, A5, OLD, None, []),
    ("a new error", MAIN, A5, OLD + "\nAcme now reads two Ledgers.\n",
     [f"sternly: {A5} after this change", f"1 error(s) from the checker {ADDS}", "line 7", "“now” is not approved", "`git commit` stops",
      "had 1 error(s) at HEAD", NOTE, "does not prove STE"], []),
    ("an old error stays when its line changes", MAIN, A5, OLD.replace("each day", "each hour"), [NONE, "had 1 error(s) at HEAD"], [ADDS]),
    ("the old error is removed", MAIN, A5, CLEAN, [NONE], ["at HEAD", ADDS]),
    ("a clean file gets an error", MAIN, A12, CLEAN + "\nIt's good.\n", [f"1 error(s) from the checker {ADDS}", "contraction"], ["at HEAD"]),
    ("a new file with an error", MAIN, A13, "# New\n\nAcme now reads a Ledger.\n", [f"1 error(s) from the checker {ADDS}", "line 3"], ["at HEAD"]),
    ("a new clean file", MAIN, A13, "# New\n\nAcme reads a Ledger.\n", [NONE], [ADDS]),
    ("a file that the config does not name", MAIN, "docs/notes.md", BAD + "\n", None, []),
    ("a file in a subfolder: * stays in one folder", MAIN, "docs/adr/old/0001.md", BAD + "\n", None, []),
    ("no config: no note", NO_CFG, A5, OLD + "\nAcme now reads two Ledgers.\n", None, []),
    ("records false: files are examined", OFF, "README.md", BAD + "\n", [f"1 error(s) from the checker {ADDS}"], []),
    ("** names a file in a subfolder", OFF, "docs/deep/notes.md", BAD + "\n", [f"1 error(s) from the checker {ADDS}"], []),
    ("config that is not JSON", BAD_JSON, A5, CLEAN, ["the config is not correct", "was not examined"], []),
]
RULES_ADD, NO_RULES = "Rules: {} error(s) that this change adds", "adds no error of the rules of this file"
FILE_CASES += [
    ("house: a new date label", HOUSE, A5, OLDH + "\n**Change 2026-11-23.** Acme reads two Ledgers.\n",
     [RULES_ADD.format(1), "A paragraph with a date label: **Change 2026-11-23.**.", "in its place", "had 2 such item(s) at HEAD"], []),
    ("house: a label with the period after the bold text", HOUSE, A5, OLDH + "\n**Amended 2026-11-25**. Acme reads two Ledgers.\n",
     ["A paragraph with a date label: **Amended 2026-11-25**."], []),
    ("house: new pointers", HOUSE, A5, OLDH + "\nAcme reads a Ledger (PR #32). Refer to issue #99, and to https://github.com/example/house/pull/41.\n",
     [RULES_ADD.format(3), "A pointer to an issue, a PR, or a comment: #32, #99, github.com/example/house/pull/41."], []),
    ("house: an old label and an old pointer stay", HOUSE, A5, OLDH.replace("each hour", "each day"), [NO_RULES, "had 2 such item(s) at HEAD"], ["Correct each one:\n"]),
    ("house: a pointer in a code span or a code block is not a pointer", HOUSE, A12, CLEAN + "\nThe color is `#123`.\n\n```\nPR #55\n```\n", [NO_RULES], ["#123", "#55"]),
    ("house: a bold word that is not a label", HOUSE, A12, CLEAN + "\n**Change** is a word.\n", [NO_RULES], ["date label"]),
    ("house: the Open list can give an issue number", HOUSE, A12, CLEAN + OPEN, [NO_RULES], ["A pointer"]),
    ("house: a pointer above the Open list", HOUSE, A12, CLEAN.rstrip("\n") + " Refer to #24.\n" + OPEN, [RULES_ADD.format(1), "comment: #24."], ["Open list is not"]),
    ("house: the Open list is not the last section", HOUSE, A12, CLEAN + OPEN + "\nAcme reads a Ledger each hour.\n", ["The Open list is not the last section: line 9"], []),
    ("house: two Open lists", HOUSE, A12, CLEAN + OPEN + OPEN, [RULES_ADD.format(1), "The file has 2 Open lists (lines 5, 9)"], []),
    ("house: a new file with a label and a pointer", HOUSE, A13, CLEAN + "\n**Change 2026-11-23.** Acme reads two Ledgers. Source: PR #32.\n",
     [RULES_ADD.format(2)], ["at HEAD"]),
    ("group: the house rules are for their group only", HOUSE, "docs/notes.md", "**Change 2026-11-23.** Acme reads a Ledger (PR #32).\n", [NONE], ["Rules:"]),
    ("group: report mode does not name the commit", HOUSE, "docs/notes.md", BAD + "\n", [f"1 error(s) from the checker {ADDS}"], ["git commit"]),
    ("group: block mode names the commit", HOUSE, A12, CLEAN + "\nIt's good.\n", ["`git commit` stops"], []),
    ("group: exclude", HOUSE, "docs/archive/old.md", BAD + "\n", None, []),
    ("group: a mode that is not known", BAD_MODE, "docs/x.md", BAD + "\n", ["the config is not correct", '"mode" must be "block" or "report"'], []),
    ("group: a house rule that is not known", BAD_RULE, "docs/x.md", BAD + "\n",
     ["the config is not correct", "not correct: no-fun", "If a newer version of STErnly has this rule, update the plugin"], []),
    ("group: a key that is not known", BAD_GROUP_KEY, "docs/x.md", BAD + "\n",
     ["the config is not correct", "a key that is not known: largest", "If a newer version of STErnly has this key, update the plugin"], []),
    ("a key of rule-levels that is not known", BAD_LEVEL_KEY, A5, CLEAN, ["the config is not correct", "was not examined"] + LEVEL_KEY, []),
]
FILE_CASES += [
    ("limit: a file in its limit", LIMIT, A12, CLEAN + LINE4, ["Length: 12 words. The limit of this file is 12."], [SHORTER, "git commit"]),
    ("limit: a file longer than its limit, block mode", LIMIT, A12, CLEAN + LINE6,
     [f"Length: 14 words. The limit of this file is 12 ({LIMIT}/.sternly.json). {SHORTER}", LONGER], ["the file had"]),
    ("limit: report mode does not name the commit", LIMIT, "docs/notes.md", NOTES15, ["Length: 15 words. The limit of this file is 12 (", SHORTER], ["git commit"]),
    ("limit: a file that was longer at HEAD keeps its length", LIMIT, A5, OLD.replace("each day", "each hour"),
     ["Length: 13 words. The limit of this file is 12, and the file had 13 at HEAD. This change did not make it longer."], [SHORTER, LONGER]),
    ("limit: a file that was longer at HEAD cannot get longer", LIMIT, A5, OLD + LINE4,
     ["Length: 17 words. The limit of this file is 12, and the file had 13 at HEAD (", SHORTER, LONGER], []),
    ("limit: a code block has no words", LIMIT, A12, CLEAN + "\n```\n" + "word " * 30 + "\n```\n", ["Length: 8 words. The limit of this file is 12."], [SHORTER]),
    ("limit: an item with no limit has no line about the length", MAIN, A12, CLEAN + LINE6, [NONE], ["Length:"]),
    ("limit: a limit that is not a number of words", BAD_LIMIT, "docs/x.md", GOOD + "\n",
     ["the config is not correct", '"limit" of an item of "files" must be a number of words, 1 or more'], []),
]
for name, repo, rel, text, needles, absent in FILE_CASES:
    path = pathlib.Path(repo) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    code, _, note = run("PostToolUse", "Edit", {"file_path": str(path)}, repo)
    ok = code == 0 and (not note if needles is None else matches(note, needles, absent))
    report(ok, f"file: {name}", repr(note))
    git(repo, "reset", "-q", "--hard")
    git(repo, "clean", "-qfd")

# PreToolUse: `git commit` with a changed file that the config names.
C = MAIN
COMMIT_CASES = [
    # name, repo, files to write, files to stage first, command, cwd, expected decision, texts the reason must contain, must not
    ("commit: no file of the config changed", C, {"README.md": "y\n"}, [], "git commit -am x", C, "allow", None, []),
    ("commit: a clean change", C, {A12: CLEAN + "\nAcme reads two Ledgers.\n"}, [], f"git -C {C} add {A12} && git -C {C} commit -m x", OUT, "allow", None, []),
    ("commit: an old error stays", C, {A5: OLD.replace("each day", "each hour")}, [], "git commit -am x", C, "allow", None, []),
    ("commit: an added error", C, {A5: OLD + "\nAcme now reads two Ledgers.\n"}, [], "git commit -am x", C, "deny",
     ["git did not commit", f"{A5} line 7", "“now” is not approved", "Correct the text, then commit again", NOTE], ["line 5"]),
    ("commit: an added error, staged only", C, {A5: OLD + "\nAcme now reads two Ledgers.\n"}, [A5], f"git -C {C} commit -m x", OUT, "deny", [f"{A5} line 7"], []),
    ("commit: git -C $W with W set before", C, {A12: CLEAN + "\nIt's good.\n"}, [],
     f"W={C}; git -C $W add {A12} && git -C $W commit -m x", OUT, "deny", [f"{A12} line 5", "contraction"], []),
    ("commit: git -C ${W}/docs with W set before", C, {A12: CLEAN + "\nIt's good.\n"}, [],
     f'W="{C}"\ngit -C "${{W}}/docs" commit -am x', OUT, "deny", [f"{A12} line 5"], []),
    ("commit: unresolved -C, cwd is not the repo", C, {A12: CLEAN + "\nIt's good.\n"}, [], "W=$(pwd); git -C $W commit -am x", OUT, "allow", None, []),
    ("commit: unresolved -C, cwd is the repo", C, {A12: CLEAN + "\nIt's good.\n"}, [], "W=$(pwd); git -C $W commit -am x", C, "deny", ["contraction"], []),
    ("commit: a new file with an error", C, {A13: "# New\n\nAcme now reads a Ledger.\n"}, [], f"git -C {C} add {A13} && git -C {C} commit -m x", OUT, "deny",
     [f"{A13} line 3", "“now” is not approved"], []),
    ("commit: a new clean file", C, {A13: "# New\n\nAcme reads a Ledger.\n"}, [], f"git -C {C} add {A13} && git -C {C} commit -m x", OUT, "allow", None, []),
    ("commit: echo of git commit", C, {A5: OLD + "\nAcme now reads two Ledgers.\n"}, [], "echo git commit -am x", C, "allow", None, []),
    ("commit: a file that the config does not name", C, {"docs/notes.md": BAD + "\n"}, [], "git add -A && git commit -m x", C, "allow", None, []),
    ("commit: a directory in no repo", C, {}, [], f"git -C {OUT} commit -m x", OUT, "allow", None, []),
    ("commit: no config", NO_CFG, {A5: OLD + "\nAcme now reads two Ledgers.\n"}, [], "git commit -am x", NO_CFG, "allow", None, []),
    ("commit: records false, files are examined", OFF, {"README.md": BAD + "\n"}, [], "git commit -am x", OFF, "deny", ["README.md line 1"], []),
    ("commit: empty config names no file", MIN, {A5: OLD + "\nAcme now reads two Ledgers.\n"}, [], "git commit -am x", MIN, "allow", None, []),
]
COMMIT_CASES += [
    ("house commit: a new date label", HOUSE, {A5: OLDH + "\n**Change 2026-11-24.** Acme reads two Ledgers.\n"}, [], "git commit -am x", HOUSE, "deny",
     [f"{A5} line 7: A paragraph with a date label: **Change 2026-11-24.**"], ["2026-11-07"]),
    ("house commit: a new pointer", HOUSE, {A12: CLEAN + "Refer to #41.\n"}, [], "git commit -am x", HOUSE, "deny", [f"{A12} line 4", "comment: #41."], []),
    ("house commit: an old label and an old pointer stay", HOUSE, {A5: OLDH.replace("each hour", "each day")}, [], "git commit -am x", HOUSE, "allow", None, []),
    ("group commit: report mode does not stop the commit", HOUSE, {"docs/notes.md": BAD + "\n**Change 2026-11-24.** PR #7.\n"}, [], "git add -A && git commit -m x", HOUSE, "allow", None, []),
    ("group commit: exclude", HOUSE, {"docs/archive/old.md": BAD + "\n"}, [], "git add -A && git commit -m x", HOUSE, "allow", None, []),
    ("group commit: a config that is not correct stops the commit", BAD_MODE, {"docs/x.md": GOOD + "\n"}, [], "git add -A && git commit -m x", BAD_MODE, "deny",
     ["git did not commit: the config is not correct.", '"mode" must be', "Stop and tell the user."], ["A change adds an error"]),
    ("commit: a key of rule-levels that is not known stops the commit", BAD_LEVEL_KEY, {A12: CLEAN + "\nAcme reads two Ledgers.\n"}, [],
     "git commit -am x", BAD_LEVEL_KEY, "deny", ["git did not commit: the config is not correct."] + LEVEL_KEY, ["A change adds an error"]),
]
COMMIT_CASES += [
    ("limit commit: a file in its limit", LIMIT, {A12: CLEAN + LINE4}, [], "git commit -am x", LIMIT, "allow", None, []),
    ("limit commit: a file longer than its limit", LIMIT, {A12: CLEAN + LINE6}, [], "git commit -am x", LIMIT, "deny",
     ["git did not commit", f"{A12}: Length: 14 words. The limit of this file is 12 (", SHORTER, f"the hook read {LIMIT}/.sternly.json"], ["the file had"]),
    ("limit commit: report mode does not stop the commit", LIMIT, {"docs/notes.md": NOTES15}, [], "git add -A && git commit -m x", LIMIT, "allow", None, []),
    ("limit commit: a file that was longer at HEAD keeps its length", LIMIT, {A5: OLD.replace("each day", "each hour")}, [], "git commit -am x", LIMIT, "allow", None, []),
    ("limit commit: a file that was longer at HEAD cannot get longer", LIMIT, {A5: OLD + LINE4}, [], "git commit -am x", LIMIT, "deny",
     [f"{A5}: Length: 17 words. The limit of this file is 12, and the file had 13 at HEAD"], ["not approved"]),
    ("limit commit: a new file longer than its limit", LIMIT, {A13: "# New\n\n" + NOTES15}, [], f"git -C {LIMIT} add {A13} && git -C {LIMIT} commit -m x", OUT, "deny",
     [f"{A13}: Length: 16 words. The limit of this file is 12 ("], ["the file had"]),
    ("limit commit: a limit that is not a number of words stops the commit", BAD_LIMIT, {"docs/x.md": GOOD + "\n"}, [], "git add -A && git commit -m x", BAD_LIMIT, "deny",
     ["git did not commit: the config is not correct.", '"limit" of an item of "files" must be'], []),
]
for name, repo, files, staged, cmd, cwd, want, needle, absent in COMMIT_CASES:
    for rel, text in files.items():
        (pathlib.Path(repo) / rel).parent.mkdir(parents=True, exist_ok=True)
        (pathlib.Path(repo) / rel).write_text(text)
    for rel in staged:
        git(repo, "add", rel)
    code, got, reason = run("PreToolUse", "Bash", {"command": cmd}, cwd)
    git(repo, "reset", "-q", "--hard")
    git(repo, "clean", "-qfd")
    report(got == want and matches(reason, needle, absent) and code == 0, f"{name}: {got}", f"(wanted {want}, exit {code}) {reason!r}")

# The globs of `files`.
for pattern, path, want in [
    ("docs/adr/*.md", "docs/adr/0001-x.md", True), ("docs/adr/*.md", "docs/adr/old/0001-x.md", False),
    ("docs/adr/*.md", "docs/adr/0001-x.mdx", False), ("**/*.md", "README.md", True), ("**/*.md", "a/b/c.md", True),
    ("docs/**", "docs/a/b.md", True), ("docs/**/*.md", "docs/b.md", True), ("docs/**/*.md", "other/b.md", False),
    ("README.md", "README.md", True), ("README.md", "docs/README.md", False), ("doc?/x.md", "docs/x.md", True),
]:
    report(bool(guard.glob_re(pattern).fullmatch(path)) == want, f"glob: {pattern} {'has' if want else 'does not have'} {path}")

# The command line.
def cli(args, cwd, want_code, needles=()):
    p = subprocess.run([sys.executable, CLI] + args, capture_output=True, text=True, cwd=cwd, env=ENV)
    out = p.stdout + p.stderr
    report(p.returncode == want_code and all(n in out for n in needles), "cli: sternly " + " ".join(args[:2]),
           f"(exit {p.returncode}, wanted {want_code}) {out[-400:]!r}")


cli(["lint", f"{F}/good.md", "--brief"], MAIN, 0, ["TOTAL: 0 errors"])
cli(["lint", f"{F}/bad.md", "--brief"], MAIN, 1, ["“now” is not approved", "TOTAL: 1 errors"])
cli(["lint", f"{F}/bad.md", "--json"], NO_CFG, 1, ['"errors": 1'])
cli(["lint", f"{F}/edit30-swap.md", "--base", f"{F}/edit30-line.md", "--brief"], MAIN, 1, ["1 errors added"])
cli(["check", "comment", f"{F}/good.md"], MAIN, 0, ["OK: this comment can go"])
cli(["check", "comment", f"{F}/long.md"], MAIN, 1, ["180 words"])
cli(["check", "issue-body", f"{F}/bad.md"], MAIN, 1, ["“now” is not approved"])
cli(["check", "comment", f"{F}/good.md"], NO_CFG, 1, ["not in a git repo that has a .sternly.json"])
cli(["check", "ticket", f"{F}/good.md"], MAIN, 1, ["usage:"])
cli(["nope"], MAIN, 1, ["no command"])
cli(["lint", f"{F}/good.md", "--brief"], BAD_LEVEL_KEY, 2, ["the config is not correct"] + LEVEL_KEY)
cli(["check", "comment", f"{F}/good.md"], BAD_LEVEL_KEY, 1, ["the config is not correct"] + LEVEL_KEY)

# sternly check file: each problem of a file, also a problem that the file had at HEAD, and its number of words.
for name, args, cwd, want_code, needles in [
    ("a file with no error", [f"{LIMIT}/{A12}"], LIMIT, 0, [f"OK: {A12} has no error (8 words, the limit is 12, 0 STE errors)."]),
    ("an error and the length that the file had at HEAD, from a different directory", [f"{LIMIT}/{A5}"], OUT, 1,
     [f"{A5}: 1 STE error(s), 13 words, the limit is 12.", f"- STE: 1 error(s) from the checker (the hook read {LIMIT}/.sternly.json)",
      "“now” is not approved", f"- Length: 13 words. The limit of this file is 12 ({LIMIT}/.sternly.json). {SHORTER}"]),
    ("a relative path", [A12], LIMIT, 0, [f"OK: {A12} has no error"]),
    ("an item with no limit", [f"{MAIN}/{A12}"], MAIN, 0, [f"OK: {A12} has no error (8 words, no limit, 0 STE errors)."]),
    ("a file that no item of files has", [f"{LIMIT}/README.md"], LIMIT, 0,
     ["OK: README.md has no error (1 words, no limit, 0 STE errors).", 'No item of "files"', "the hook does not examine this file"]),
    ("the house rules of the item, also for the text at HEAD", [f"{HOUSE}/{A5}"], HOUSE, 1,
     [f"{A5}: 0 STE error(s), ", "- Rules: 2 item(s) that the rules of this file do not permit",
      "line 5: A paragraph with a date label: **Change 2026-11-07.**", "line 5: A pointer to an issue, a PR, or a comment: #18"]),
    ("a file that is not there", [f"{LIMIT}/docs/none.md"], LIMIT, 1, ["the file is not there"]),
    ("a repo with no config", [f"{NO_CFG}/{A5}"], NO_CFG, 1, ["not in a git repo that has a .sternly.json"]),
    ("a config that is not correct", [f"{BAD_LIMIT}/README.md"], BAD_LIMIT, 1, ["the config is not correct", '"limit" of an item of "files"']),
]:
    p = subprocess.run([sys.executable, CLI, "check", "file"] + args, capture_output=True, text=True, cwd=cwd, env=ENV)
    out = p.stdout + p.stderr
    report(p.returncode == want_code and all(n in out for n in needles), f"check file: {name}", f"(exit {p.returncode}, wanted {want_code}) {out[-500:]!r}")
for bad in (0, -5, "400", 1.5, True):
    try:
        guard.Group({"paths": "x.md", "limit": bad})
        ok = False
    except guard.ConfigError:
        ok = True
    report(ok, f"limit: {bad!r} is not a correct limit")
report(guard.Group("x.md").limit is None and guard.Group({"paths": "x.md"}).limit is None and guard.Group({"paths": "x.md", "limit": 400}).limit == 400,
       "limit: an item has no limit until the config gives one")

# The levels of the config.
LITE = make_repo("lite", {"level": "lite"})
STRICT = make_repo("strict", {"level": "strict"})
RULE_OFF = make_repo("ruleoff", {"rule-levels": {"contraction": "off", "1.1": "check"}})
BAD_LEVEL = make_repo("badlevel", {"level": "soft"})
bash_cases([
    ("level lite: a word that is not approved does not stop", f'gh pr comment 32 --body "{BAD}"', LITE, "allow", None),
    ("level lite: a contraction stops", 'gh pr comment 32 --body "It is new. It\'s good."'.replace("\\", ""), LITE, "deny", "contraction"),
    ("level strict: a name that is not in the term list stops", 'gh pr comment 32 --body "The API has a new endpoint."', STRICT, "deny", "STE"),
    ("level standard: the same text goes", 'gh pr comment 32 --body "The API has a new endpoint."', MIN, "allow", None),
    ("rule-levels: off, and a rule number", f"gh pr comment 32 --body-file {F}/levels.md", RULE_OFF, "allow", None),
    ("rule-levels: the same text stops with no levels", f"gh pr comment 32 --body-file {F}/levels.md", MIN, "deny", ["contraction", "“now” is not approved"]),
    ("level that is not known", f"gh pr comment 32 --body-file {F}/good.md", BAD_LEVEL, "deny", ["the config is not correct", '"level" must be']),
])

# Titles, commit messages, and the plain git hooks. Each is off until the config turns it on.
MSG = make_repo("msg", {"terms": ["docs/terms.tsv"], "commit-messages": True, "records": {"titles": True}, "files": ["docs/adr/*.md"]})
TRAILER = "Co-Authored-By: A Name <a@example.invalid>"
bash_cases([
    ("message: -m with an error", 'git commit -m "The API now has it."', MSG, "deny", ["The commit message has an error", "“now” is not approved"]),
    ("message: -m with no error", 'git commit -m "The API has a new endpoint."', MSG, "allow", None),
    ("message: -am with an error", 'git commit -am "The API now has it."', MSG, "deny", "The commit message has an error"),
    ("message: two -m, the second with an error", 'git commit -m "The API has it." -m "It is now new."', MSG, "deny", "“now” is not approved"),
    ("message: a heredoc with a trailer", f"git commit -m \"$(cat <<'EOF'\nThe API has a new endpoint.\n\n{TRAILER}\nEOF\n)\"", MSG, "allow", None),
    ("message: a heredoc with an error", f"git commit -m \"$(cat <<'EOF'\n{BAD}\n\n{TRAILER}\nEOF\n)\"", MSG, "deny", "The commit message has an error"),
    ("message: -F with an error", f"git -C {MSG} commit -F {F}/bad.md", OUT, "deny", "The commit message has an error"),
    ("message: a variable", 'git commit -m "$M"', MSG, "deny", ["cannot read the commit message", "git commit -F <absolute path>"]),
    ("message: no message in the command", "git commit --amend --no-edit", MSG, "allow", None),
    ("message: off in a repo that does not turn it on", 'git commit -m "The API now has it."', MAIN, "allow", None),
    ("title: with an error", f'gh pr create --title "The API now has it" --body-file {F}/good.md', MSG, "deny", ["- Title: 1 error(s)", "“now” is not approved"]),
    ("title: with no error", f'gh pr create --title "A new endpoint" --body-file {F}/good.md', MSG, "allow", None),
    ("title: an edit of the title only", 'gh issue edit 5 --title "The API now has it"', MSG, "deny", "- Title: 1 error(s)"),
    ("title: off in a repo that does not turn it on", f'gh pr create -R {R} --title "The API now has it" --body-file {F}/good.md', MAIN, "allow", None),
])


def by_hand(name, args, cwd, want_code, needles=()):
    q = subprocess.run([sys.executable, str(ROOT / "sternly" / "guard.py")] + args, capture_output=True, text=True, cwd=cwd, env=ENV)
    out = q.stdout + q.stderr
    report(q.returncode == want_code and all(n in out for n in needles), f"git hook: {name}", f"(exit {q.returncode}, wanted {want_code}) {out[-400:]!r}")


by_hand("install writes two hooks", ["install-git-hook"], MSG, 0, ["hooks/pre-commit", "hooks/commit-msg", "wrote"])
by_hand("install a second time changes nothing", ["install-git-hook"], MSG, 0, ["has the STErnly line already"])
by_hand("install in a repo with no config", ["install-git-hook"], NO_CFG, 1, ["not in a git repo that has a .sternly.json"])
# An update moved the plugin: the hook files have the path that the plugin had before, and a line of the user.
ME = str(ROOT / "sternly" / "guard.py")
HOOKS = pathlib.Path(MSG) / ".git" / "hooks"
for hook in ("pre-commit", "commit-msg"):
    (HOOKS / hook).write_text((HOOKS / hook).read_text().replace(ME, "/old/0.2.0/sternly/guard.py") + "echo mine\n")
by_hand("install after the plugin moved replaces its line", ["install-git-hook"], MSG, 0,
        [f"replaced the STErnly line of {HOOKS / 'pre-commit'}", f"replaced the STErnly line of {HOOKS / 'commit-msg'}"])
text = (HOOKS / "pre-commit").read_text() + (HOOKS / "commit-msg").read_text()
report("/old/" not in text and text.count(ME) == 2 and text.count("echo mine\n") == 2 and text.count("guard.py") == 2,
       "git hook: after the plugin moved, each hook file has the new path one time, and keeps the line of the user", repr(text))
by_hand("install after the replacement changes nothing", ["install-git-hook"], MSG, 0, ["has the STErnly line already"])
INDENT = '#!/bin/sh\nif true; then\n\tpython3 "/old/0.2.0/sternly/guard.py" git-pre-commit || exit 1\nfi\n'
(HOOKS / "pre-commit").write_text(INDENT)
by_hand("install replaces its line when the line has an indent", ["install-git-hook"], MSG, 0, [f"replaced the STErnly line of {HOOKS / 'pre-commit'}"])
report((HOOKS / "pre-commit").read_text() == INDENT.replace("/old/0.2.0/sternly/guard.py", ME),
       "git hook: the new line keeps the indent", repr((HOOKS / "pre-commit").read_text()))
(HOOKS / "commit-msg").write_text("#!/bin/sh\necho mine\n")
by_hand("install does not change a hook file that has no STErnly line", ["install-git-hook"], MSG, 0,
        ["commit-msg is there already and was not changed. Add this line to it:", f'python3 "{ME}" git-commit-msg "$1" || exit 1'])
report((HOOKS / "commit-msg").read_text() == "#!/bin/sh\necho mine\n", "git hook: the hook file of the user did not change")
(HOOKS / "commit-msg").unlink()
by_hand("install writes the hook that is not there", ["install-git-hook"], MSG, 0, [f"wrote {HOOKS / 'commit-msg'}"])
by_hand("pre-commit with no change", ["git-pre-commit"], MSG, 0)
(pathlib.Path(MSG) / A12).write_text(CLEAN + "\nIt's good.\n")
by_hand("pre-commit with an added error", ["git-pre-commit"], MSG, 1, [f"{A12} line 5", "contraction"])
p = subprocess.run(["git", "-C", MSG] + GIT + ["commit", "-q", "-am", "The API has it."], capture_output=True, text=True, env=ENV)
report(p.returncode != 0 and "contraction" in p.stderr, "git hook: git runs the pre-commit hook and stops", repr(p.stderr[-300:]))
git(MSG, "checkout", "-q", "--", ".")
by_hand("commit-msg with an error", ["git-commit-msg", f"{F}/bad.md"], MSG, 1, ["“now” is not approved"])
by_hand("commit-msg with no error", ["git-commit-msg", f"{F}/good.md"], MSG, 0)
by_hand("pre-commit with a key of rule-levels that is not known", ["git-pre-commit"], BAD_LEVEL_KEY, 1, LEVEL_KEY)
by_hand("commit-msg with a key of rule-levels that is not known", ["git-commit-msg", f"{F}/good.md"], BAD_LEVEL_KEY, 1, LEVEL_KEY)
q = subprocess.run([sys.executable, str(ROOT / "sternly" / "guard.py"), "git-pre-commit"], capture_output=True, text=True, cwd=BAD_LEVEL_KEY, env=ENV)
report(q.returncode == 1 and q.stderr.startswith("sternly: the config is not correct. ") and "a change adds an error" not in q.stderr,
       "git hook: pre-commit with a config that is not correct tells only that", repr(q.stderr[:300]))
(pathlib.Path(LIMIT) / A12).write_text(CLEAN + LINE6)
by_hand("pre-commit with a file longer than its limit", ["git-pre-commit"], LIMIT, 1, [f"{A12}: Length: 14 words. The limit of this file is 12 ("])
(pathlib.Path(LIMIT) / A12).write_text(CLEAN + LINE4)
by_hand("pre-commit with a file in its limit", ["git-pre-commit"], LIMIT, 0)

shutil.rmtree(tmp, ignore_errors=True)
print(f"\n{total} cases ({n_commands} of them `gh` commands), {failed} failed")
sys.exit(1 if failed else 0)
