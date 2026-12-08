<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo/sternly-lockup-on-dark.svg">
    <img src="assets/logo/sternly-lockup.svg" alt="STErnly" height="64">
  </picture>
</h1>

STErnly keeps the text that Claude Code writes in [ASD-STE100 Simplified Technical English](https://www.asd-ste100.org/) (STE), and keeps it short.

- **It uses the real STE dictionary.** The linter reads the full dictionary of ASD-STE100 Issue 9, which you make from your own copy of the standard: each approved word, each word that is not approved, and the approved alternatives. It is not a prompt with a summary of the rules, and it gives the same result each time.
- **It enforces length limits.** Your config gives the largest number of words in a PR body, an issue body, and a comment.
- **It stops the command.** A Claude Code hook checks each PR body, issue, comment, title, and commit message, and the Markdown files that you name. When a change adds an error, `gh` or `git commit` does not run, and Claude gets the rule, the line, and the approved words.

A change can keep the errors that the text had before. Thus you can use STErnly in a repo with old text.

## You need your own copy of the standard

ASD-STE100 has a copyright, and this repository has no text of the standard. You make the dictionary file one time from your own PDF.

1. Get ASD-STE100 **Issue 9** from the [STE downloads page](https://www.asd-ste100.org/STE_downloads.html). ASD gives it free of charge when you complete a form.
2. Make the dictionary:

   ```
   git clone https://github.com/cwfreelance/STErnly
   python3 -m pip install pymupdf
   STErnly/bin/sternly build-dictionary /path/to/ASD-STE100_ISSUE9.pdf
   ```

The file goes to `~/.local/share/sternly/dictionary.json` (or `$XDG_DATA_HOME/sternly/`). One dictionary serves each repo on the computer. Do not commit it and do not give it to other persons.

`build-dictionary` reads the page layout of Issue 9. It does not work with a different issue. Only this step needs `pymupdf`.

## Install

In Claude Code:

```
/plugin marketplace add cwfreelance/STErnly
/plugin install sternly@sternly
```

Then start a new session. The plugin gives you the hook, the `sternly` command on the `PATH` of the Bash tool, and a skill that tells Claude how to write text that passes. The hook does nothing in a repo until the repo has a config file.

Requirements: macOS or Linux, Python 3.9 or later as `python3`, `git`, and the `gh` CLI.

## Set up a repo

At the top level of the repo:

```
sternly init
```

It writes `.sternly.json` and a term list, `docs/ste-terms.tsv`, and it writes over no file. The term list has the words of your Markdown files that are not in the dictionary, most frequent first, each as a comment line. Remove the `# ` from each word that is a technical name of your project. Commit the two files.

### The config

`.sternly.json` is at the top level of the repo. All keys are optional.

| Key | With no value | Meaning |
|---|---|---|
| `terms` | no term list | Your term lists. Paths start at the top level of the repo. |
| `glossary` | no glossary | Markdown files. Each bold term of four words or fewer is a technical name. |
| `records.kinds` | all kinds | The kinds of `gh` text that the hook checks: `pr-body`, `issue-body`, `comment`. |
| `records.limits` | no limit | The largest number of words for each kind. `sternly init` writes 300, 400, and 120. |
| `records.titles` | `false` | Check the titles of PRs and issues. |
| `records.closing-comment-lines` | no limit | The largest number of lines in the comment of `gh issue close --comment`. |
| `records.unlimited-title-prefixes` | none | An issue has no word limit when its title starts with one of these texts. |
| `records` | on | `false` stops the check of all `gh` commands. |
| `files` | no file | The Markdown files that the hook checks. See below. |
| `commit-messages` | `false` | Check the message of each commit. |
| `level` | `standard` | How strict the linter is. See below. |
| `rule-levels` | none | A level for one rule. See below. |
| `dictionary` | your user folder | A different path for the dictionary. The environment variable `STERNLY_DICTIONARY` does the same for each repo. |

An empty config, `{}`, puts the STE check on each `gh` record and does nothing more.

### Which files the hook checks

`files` is a list of groups. A file gets the settings of the first group that has its path.

```json
"files": [
  { "paths": ["docs/adr/*.md"], "mode": "block",
    "rules": ["no-dated-notes", "no-issue-pointers", "open-list-last"] },
  { "paths": ["docs/**/*.md"], "exclude": ["docs/archive/**"], "mode": "report" }
]
```

- `paths` and `exclude` are globs. `*` and `?` stay in one folder. `**/` is zero or more folders. A text in the list, such as `"docs/*.md"`, is a group with that path.
- `mode` is `block` (the default) or `report`. In the two modes, the hook tells Claude the errors after each edit. Only `block` stops a commit.
- `rules` turns on house rules for the group. They are for a document that gives only the text that is applicable at this time, such as a decision record:

| House rule | What it does not permit |
|---|---|
| `no-dated-notes` | A paragraph with a date label, such as `**Change 2026-11-23.**` or `**Amended …**`. Change the text in its place. |
| `no-issue-pointers` | A pointer to an issue, a PR, or a comment (`#12`, a GitHub URL), but in an item of the Open list. |
| `open-list-last` | More than one `## Open` list, or text after it that is not one of its items. |

### Levels

| `level` | Words that are not approved | Sentence length, tenses, contractions, lists | A name that is not in the dictionary |
|---|---|---|---|
| `lite` | check | error | check |
| `standard` | error | error | check |
| `strict` | error | error | error |

Only an `error` stops a command. `rule-levels` gives `error`, `check`, or `off` to one rule number of the standard or to one type of finding, and it has priority over the level:

```json
"level": "lite",
"rule-levels": { "6.3": "check", "contraction": "off" }
```

### The term list

STE lets you add the technical names of your project. A term list has one name on each line and a tab between the fields:

```
Postgres	TN rule 1.5 category 19	database system
deploy	TV rule 1.12 category 2	to install a version on a server
```

- The category starts with `TN` for a technical noun or `TV` for a technical verb. The remainder is for the reader: give the rule and the category of the standard that permit the name.
- A term in lower case agrees with each mix of capital letters. A term with a capital letter agrees only with that capital letter.
- A term can have more than one word. The plural and the possessive form of its last word agree too.

Add a new name in the PR that first uses it: the hook reads the config and the term list of the branch of the PR.

## What the hook does

| Event | What the hook examines | Result |
|---|---|---|
| Before `gh` sends a PR body, an issue body, a comment, or a review (also `gh api`) | STE errors, the length, and the title when the config turns it on | The hook stops the command and gives the cause to Claude. |
| After Claude changes a file of `files` | The errors that the change adds | The hook gives the errors to Claude. It cannot stop the edit. |
| Before `git commit` | The errors that the change adds to each changed file of a `block` group, and the commit message when the config turns it on | The hook stops the commit. |

- **A change can keep old errors.** The hook compares an edited record with the record on GitHub, and a changed file with the file at `HEAD`. It stops only the errors and the length that the change adds.
- **The hook does not examine** code blocks, block quotes, HTML comments, trailer lines of a commit message, and the attribution line of Claude Code.
- **The hook must read the text.** It stops a command when the text comes from a pipe, from `--fill`, or from a shell variable that it cannot resolve. It tells Claude to write the text to a file and use `--body-file` or `git commit -F`.
- **A missing dictionary or an incorrect config stops the command.** The message tells Claude to stop and tell you.
- **An internal error of the hook stops nothing.** A defect in the hook must not stop your work.

The hook examines a `gh` command when the shell is in the repo, or in a worktree of it. For a command from a different directory (`gh -R owner/repo …`), give the path of the checkout in `~/.config/sternly/repos.json`: `{ "owner/repo": "/path/to/the/checkout" }`.

### Commits that Claude Code does not make

```
sternly install-git-hook
```

It writes the `pre-commit` and `commit-msg` hooks of the repo, which do the same checks for a commit from your terminal. It changes no hook file that is there: it prints the line to add. The hooks have the path of the plugin, so do this again after an update moves the plugin.

## Commands

With the plugin, `sternly` is on the `PATH` of the Bash tool of Claude Code. In a terminal, use `bin/sternly` of your clone.

| Command | What it does |
|---|---|
| `sternly lint FILE.md` | Checks Markdown files with the config of the repo. `--brief` gives only the findings, `--json` gives JSON, and `--base OLD.md` gives only the errors that the new file adds. |
| `sternly word WORD` | Tells if a word is approved, and gives the approved alternatives if it is not. Claude can ask before it writes. |
| `sternly check KIND FILE` | Tells if the hook lets `gh` send the text. The kinds are `pr-body`, `issue-body`, `comment`, and `closing`. |
| `sternly init` | Writes the config and the term list. `--dry-run` writes nothing. |
| `sternly install-git-hook` | Writes the two git hooks. |
| `sternly build-dictionary PDF` | Makes the dictionary. |

Each finding gives the line, the rule of the standard, and a severity. An `error` breaks a rule. A `check` is for a person to decide, for example a passive verb. The exit code of `lint` is 0 for no error, 1 for one error or more, and 2 for incorrect input.

## Limits

- **No error does not prove STE.** The linter finds each word in the dictionary, counts words, and finds some verb forms. It does not know the meaning of a word or its part of speech in a sentence. For example, "writes" as a noun gets no error, because WRITE is an approved verb.
- On the examples of the dictionary of the standard, the linter gives no error for 92.6% of the STE examples, and gives an error for 86.6% of the examples that are not STE (99.9% get a finding). `sternly/validate_examples.py` does this measurement with your dictionary.
- The hook cannot see a `gh` command in a script file, and it does not examine `gh api graphql`.
- CI cannot run the linter on your text, because the dictionary cannot go into a repo.

## Tests

```
python3 tests/run_tests.py && python3 tests/test_levels.py && python3 tests/test_cli.py
```

The tests need only git and Python. They use a very small test dictionary and a `gh` that reads from a file. They send nothing to GitHub.

## License

MIT. See [LICENSE](LICENSE).

ASD-STE100 is a copyright and a trademark of ASD, the AeroSpace, Security and Defence Industries Association of Europe. This project is not a product of ASD, and ASD did not examine or approve it.
