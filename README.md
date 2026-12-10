<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo/sternly-lockup-on-dark.svg">
    <img src="assets/logo/sternly-lockup.svg" alt="STErnly" height="80">
  </picture>
</p>

<p align="center"><strong>Make Claude make sense to Claude. Tuneable ASD-STE100 linter with word limits on top.</strong></p>

<p align="center">
  <a href="https://github.com/cwfreelance/STErnly/actions/workflows/test.yml"><img src="https://github.com/cwfreelance/STErnly/actions/workflows/test.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/cwfreelance/STErnly" alt="MIT license"></a>
  <a href="https://www.python.org"><img src="https://img.shields.io/badge/python-3.9+-3776AB?logo=python&logoColor=white" alt="Python 3.9 or later"></a>
</p>

---

STErnly is a plugin for Claude Code and checks Claude's text against [ASD-STE100 Simplified Technical English](https://www.asd-ste100.org/) (STE), and length limits that you give. When a change adds an error, `gh` or `git commit` does not run, and Claude gets the rule, the line, and the approved words.

The check uses the full dictionary of ASD-STE100 Issue 9, not a prompt with a summary of the rules. Thus it gives the same result each time. ASD-STE100 has a copyright, and this repository has no text of the standard. STErnly makes the dictionary file one time, on your computer, from your own PDF.

## Get started

You do each step in Claude Code. Requires macOS or Linux, Python 3.9 or later as `python3`, `git`, and the `gh` CLI.

1. **Install the plugin.** Then start a new session.

   ```text
   /plugin marketplace add cwfreelance/STErnly
   /plugin install sternly@sternly
   ```

2. **Get the PDF.** Get ASD-STE100 **Issue 9** from the [STE downloads page](https://www.asd-ste100.org/STE_downloads.html). ASD gives it free of charge when you complete a form. Only Issue 9 works.

3. **Set up a repo.** At the top level of the repo, type:

   ```text
   /sternly:setup
   ```

   Claude does the work, and you make the decisions:

   - Claude makes the dictionary when your computer has none. It finds the PDF in `Downloads`, `Desktop`, or `Documents`. You tell Claude if the file is correct, or give its path.
   - You tell Claude which Markdown files the hook checks, what an error does, and how strict the check is. If the repo has a glossary file, you tell Claude if it gives technical names.
   - Claude writes `.sternly.json` and a term list, `docs/ste-terms.tsv`.
   - Claude proposes the technical names of your project for the term list. It adds only the names that you accept.
   - Claude offers to commit the files, and to add the same check to commits from [a terminal](#in-a-terminal).

The hook does nothing in a repo that has no `.sternly.json`: type `/sternly:setup` in each repo that you add. If the repo has a `.sternly.json` from a different person, setup keeps it, and changes in it only what you tell it to change.

The hook stops only an error that a change adds, so the text that was there before the setup keeps its errors. To remove them, type `/sternly:rewrite` and the files, for example `/sternly:rewrite docs/adr/*.md`. Claude writes each file again until the check finds no error, keeps each fact, and shows you what changed. A number after the files, for example `400`, is the largest number of words for each file.

The dictionary goes to `~/.local/share/sternly/dictionary.json` (or `$XDG_DATA_HOME/sternly/`). One dictionary is sufficient for all the repos on the computer. Do not commit it and do not give it to other persons. To read the PDF, STErnly can get a library from the network for that one run. It installs nothing in your Python.

## What the hook does

| Event | What the hook examines | Result |
|---|---|---|
| Before `gh` sends a PR body, an issue body, a comment, or a review (also `gh api`) | STE errors, the length, and the title when the config turns it on | The hook stops the command and gives the cause to Claude. |
| After Claude changes a file of `files` | The errors that the change adds | The hook gives the errors to Claude. It cannot stop the edit. |
| Before `git commit` | The errors that the change adds to each changed file of a `block` group, and the commit message when the config turns it on | The hook stops the commit. |

- **A change can keep old errors.** The hook compares an edited record with the record on GitHub, and a changed file with the file at `HEAD`. It stops only the errors and the length that the change adds. Thus you can use STErnly in a repo with old text.
- **The hook does not examine** code blocks, block quotes, HTML comments, trailer lines of a commit message, and the attribution line of Claude Code.
- **The hook must read the text.** It stops a command when the text comes from a pipe, from `--fill`, or from a shell variable that it cannot resolve. It tells Claude to write the text to a file and use `--body-file` or `git commit -F`.
- **A missing dictionary or an incorrect config stops the command.** The message tells Claude to stop and tell you. For a missing dictionary, it tells you to type `/sternly:setup`.
- **An internal error of the hook stops nothing.** A defect in the hook must not stop your work.

The hook examines a `gh` command when the shell is in the repo, or in a worktree of it. For a command from a different directory (`gh -R owner/repo …`), give the path of the checkout in `~/.config/sternly/repos.json`: `{ "owner/repo": "/path/to/the/checkout" }`.

## Configuration

### The config

`.sternly.json` is at the top level of the repo. All keys are optional.

| Key | With no value | Meaning |
|---|---|---|
| `terms` | no term list | Your term lists. Paths start at the top level of the repo. |
| `glossary` | no glossary | Markdown files. Each bold term of four words or fewer is a technical name. |
| `glossary-exclude` | none | Bold texts of the glossary files that are not technical names, for example a word that is bold for emphasis. |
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
| `dictionary` | your user folder | A different path for the dictionary. A relative path starts at the first worktree that `git worktree list` gives, so each worktree uses the same file. The environment variable `STERNLY_DICTIONARY` gives a path for all repos. |

An empty config, `{}`, puts the STE check on each `gh` record and does nothing more.

### Which files the hook checks

`files` is a list of groups. A file gets the settings of the first group that has its path.

```json
"files": [
  { "paths": ["docs/adr/*.md"], "mode": "block", "limit": 600,
    "rules": ["no-dated-notes", "no-issue-pointers", "open-list-last"] },
  { "paths": ["docs/**/*.md"], "exclude": ["docs/archive/**"], "mode": "report" }
]
```

- `paths` and `exclude` are globs. `*` and `?` stay in one folder. `**/` is zero or more folders. A text in the list, such as `"docs/*.md"`, is a group with that path.
- `mode` is `block` (the default) or `report`. In the two modes, the hook tells Claude the errors after each edit. Only `block` stops a commit.
- `limit` is the largest number of words in a file of the group. With no `limit`, a file has no largest number. The hook does not count the text that it does not examine. A file that was longer at `HEAD` can keep its length, but a change cannot make it longer.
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

Only an `error` stops a command. `rule-levels` gives `error`, `check`, or `off` to one key, and it has priority over the level:

```json
"level": "lite",
"rule-levels": { "6.3": "check", "contraction": "off" }
```

A key is a rule number of the standard (`6.3`, `1.12`, `GR-7`) or a type, and `sternly lint` shows the two for each error. A section number alone, for example `3`, is not a key. A key that is not known makes the config incorrect: the message gives each type, and the nearest known key if there is one.

### The term list

STE lets you add the technical names of your project. A term list has one name on each line and a tab between the fields:

```text
Postgres	TN rule 1.5 category 19	database system
deploy	TV rule 1.12 category 2	to install a version on a server
```

- The category starts with `TN` for a technical noun or `TV` for a technical verb. The remainder is for the reader: give the rule and the category of the standard that permit the name.
- A term in lower case agrees with each mix of capital letters. A term with a capital letter agrees only with that capital letter.
- A term can have more than one word. The plural and the possessive form of its last word agree too.

Add a new name in the PR that first uses it: the hook reads the config and the term list of the branch of the PR.

## Commands

With the plugin, `sternly` is on the `PATH` of the Bash tool of Claude Code. In a terminal, use `bin/sternly` of your clone. The plugin also has a skill that tells Claude how to write text that passes.

| Command | What it does |
|---|---|
| `sternly lint FILE.md` | Checks Markdown files with the config of the repo. `--brief` gives only the findings, `--json` gives JSON, and `--base OLD.md` gives only the errors that the new file adds. |
| `sternly word WORD` | Tells if a word is approved, and gives the approved alternatives if it is not. Claude can ask before it writes. |
| `sternly check KIND FILE` | Tells if the hook lets `gh` send the text. The kinds are `pr-body`, `issue-body`, `comment`, and `closing`. |
| `sternly check file FILE.md` | Tells each error of a Markdown file of the repo, also the errors that it had before. It gives the number of words and the `limit`. |
| `sternly categories` | Prints the categories of technical nouns and technical verbs of the standard, for the term list. |

Each finding gives the line, the rule of the standard, and a severity. An `error` breaks a rule. A `check` is for a person to decide, for example a passive verb. The exit code of `lint` is 0 for no error, 1 for one error or more, and 2 for incorrect input or an incorrect config.

On the command line of `sternly lint`, `--terms`, `--glossary`, or `--dictionary` replaces each term list, the glossary, and the dictionary of the config. `--level` or `--rule KEY=LEVEL` replaces the `level` and the `rule-levels` of the config. `sternly --help` tells more about each command. The commands of the setup are below.

## In a terminal

Each step of the setup also works with no Claude Code:

```sh
git clone https://github.com/cwfreelance/STErnly
STErnly/bin/sternly build-dictionary /path/to/ASD-STE100_ISSUE9.pdf
```

- **`sternly build-dictionary PDF`** makes the dictionary. It prints `4 parse problems`: they are normal for Issue 9, and the four entries are in the dictionary. Only this command uses [PyMuPDF](https://pymupdf.readthedocs.io). When your Python does not have it, [uv](https://docs.astral.sh/uv/) gets it. With no `uv` on the `PATH`, a virtual environment in a temporary folder gets it.
- **`sternly init`**, at the top level of a repo, writes `.sternly.json` when the repo has none. It adds each folder that has Markdown to `files`, in the mode `report`. `--files`, `--mode`, `--level`, and `--glossary` give different values. `--dry-run` writes nothing.
- **The term list of `sternly init`** is the first file of `terms` (`docs/ste-terms.tsv` in a new config). When the file is not there, `init` writes it. The file has the words of your Markdown files that are not in the dictionary, most frequent first, each as a comment line. Remove the `# ` from each technical name of your project. When the file is there, `init` does not change it: it prints those lines for you to copy.
- **`sternly install-git-hook`** writes the `pre-commit` and `commit-msg` hooks of the repo, which do the same checks for a commit from your terminal. It does not change a hook file of yours: it prints the line to add. The line has the path of the plugin. After an update moves the plugin, do the command again: it replaces its line.

## Limits

- **No error does not prove STE.** The linter finds each word in the dictionary, counts words, and finds some verb forms. It does not know the meaning of a word or its part of speech in a sentence. For example, "writes" as a noun gets no error, because WRITE is an approved verb.
- On the examples of the dictionary of the standard, the linter gives no error for 92.6% of the STE examples, and gives an error for 86.6% of the examples that are not STE (99.9% get a finding). `sternly/validate_examples.py` does this measurement with your dictionary.
- The hook cannot see a `gh` command in a script file, and it does not examine `gh api graphql`.
- CI cannot run the linter on your text, because the dictionary cannot go into a repo.

## Development

STErnly uses only the standard library of Python. Run the tests:

```sh
python3 tests/run_tests.py && python3 tests/test_levels.py && python3 tests/test_cli.py
```

The tests need only git and Python. They use a very small test dictionary and a `gh` that reads from a file, and send nothing to GitHub. CI runs them on Python 3.9 and 3.13 on every pull request.

```text
bin/sternly               the command line
sternly/
├── ste_lint.py           the linter
├── rule_keys.py          the keys of rule-levels and --rule
├── guard.py              the hook: gh records, edited files, and commits
├── build_dictionary.py   makes the dictionary from your PDF
├── paths.py              the path of the dictionary
├── word.py               sternly word and sternly categories
├── init.py               sternly init
└── validate_examples.py  measures the linter on the examples of the standard
hooks/                    the hook config of the plugin, and its wrapper
skills/setup/             the skill /sternly:setup
skills/rewrite/           the skill /sternly:rewrite
skills/ste/               the skill that tells Claude how to write STE
.claude-plugin/           the plugin manifest, the marketplace manifest, and the icon
examples/                 an example config and an example term list
tests/                    the tests and their very small dictionary
assets/logo/              the logo
```

## Contributing

Bug reports, ideas, and pull requests are welcome: [open an issue](https://github.com/cwfreelance/STErnly/issues/new). Do not put text of the standard in an issue or a pull request.

## Credits

- The wordmark is set in [Archivo](https://fonts.google.com/specimen/Archivo) under the [SIL Open Font License](https://openfontlicense.org).

ASD-STE100 is a copyright and a trademark of ASD, the AeroSpace, Security and Defence Industries Association of Europe. This project is not a product of ASD, and ASD did not examine or approve it.

## License

[MIT](LICENSE)
