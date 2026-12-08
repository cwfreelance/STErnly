# STErnly

STErnly keeps the text that Claude Code writes in [ASD-STE100 Simplified Technical English](https://www.asd-ste100.org/) (STE). It has two parts:

- **A linter.** It checks Markdown against the dictionary and the writing rules of ASD-STE100 Issue 9. It is a Python script with no dependencies, and it gives the same result each time.
- **A Claude Code hook.** It runs the linter on each PR body, issue body, and comment before `gh` sends it, and on the Markdown files that you name before `git commit`. It stops the command when a change adds an error.

A prompt that tells an agent to write in STE is not sufficient, because the agent does not know when it fails. The hook gives the agent the rule that it broke, the line, and the approved words, and the agent corrects the text.

## You need your own copy of the standard

ASD-STE100 has a copyright, and this repository has no text of the standard. The linter reads a dictionary file that you make one time from your own PDF.

1. Get ASD-STE100 **Issue 9** from the [STE downloads page](https://www.asd-ste100.org/STE_downloads.html). ASD gives it free of charge when you complete a form.
2. Make the dictionary:

   ```
   git clone https://github.com/cwfreelance/STErnly
   python3 -m pip install pymupdf
   STErnly/bin/sternly build-dictionary /path/to/ASD-STE100_ISSUE9.pdf
   ```

The file goes to `~/.local/share/sternly/dictionary.json` (or `$XDG_DATA_HOME/sternly/`). One dictionary serves each repo on the computer. Do not commit it and do not give it to other persons.

`build-dictionary` reads the page layout of Issue 9. It does not work with a different issue. Only this step needs `pymupdf`.

## Install the hook

In Claude Code:

```
/plugin marketplace add cwfreelance/STErnly
/plugin install sternly@sternly
```

Then start a new session. The hook does nothing in a repo until the repo has a config file.

Requirements: macOS or Linux, Python 3.9 or later as `python3`, `git`, and the `gh` CLI.

## Set up a repo

Put a file `.sternly.json` at the top level of the repo, and commit it. An empty object, `{}`, is a correct config: it puts the STE check on each `gh` record. This is a full config:

```json
{
  "terms": ["docs/ste-terms.tsv"],
  "glossary": ["GLOSSARY.md"],
  "files": ["docs/adr/*.md", "docs/guides/**/*.md"],
  "records": {
    "limits": { "pr-body": 300, "issue-body": 400, "comment": 120 },
    "closing-comment-lines": 1,
    "unlimited-title-prefixes": ["Spec:"]
  }
}
```

| Key | Meaning |
|---|---|
| `terms` | Your term lists. Paths start at the top level of the repo. |
| `glossary` | Markdown files. Each bold term of four words or fewer is a technical name. |
| `files` | The Markdown files that the hook checks after an edit and before a commit. `*` and `?` stay in one folder. `**/` is zero or more folders. |
| `records` | Settings for the text that `gh` sends. `false` stops the check of `gh` commands. |
| `records.limits` | The largest number of words in a PR body, an issue body, and a comment. A kind with no number has no limit. |
| `records.closing-comment-lines` | The largest number of lines in the comment of `gh issue close --comment`. |
| `records.unlimited-title-prefixes` | An issue has no word limit when its title starts with one of these texts. |
| `dictionary` | A different path for the dictionary. The environment variable `STERNLY_DICTIONARY` does the same for each repo. |

All keys are optional. With no `files`, the hook checks no file. With no `limits`, a record has no length limit.

### The term list

STE lets you add the technical names of your project to the dictionary. A term list is a text file with one name on each line and a tab between the fields:

```
# term<TAB>category<TAB>note
Postgres	TN rule 1.5 category 19	database system
endpoint	TN rule 1.5 category 19	URL of an API
deploy	TV rule 1.12 category 2	to install a version on a server
```

- The category starts with `TN` for a technical noun or `TV` for a technical verb. The remainder is for the reader: give the rule and the category of the standard that permit the name.
- A term in lower case agrees with each mix of capital letters. A term with a capital letter agrees only with that capital letter.
- A term can have more than one word. The plural and the possessive form of its last word agree too.

The linter prints each claimed name in a list at the end of its report, so that a person can examine the claims. Add a new name in the PR that first uses it: the hook reads the term list of the branch of the PR.

## What the hook does

| Event | What the hook examines | Result |
|---|---|---|
| Before `gh` sends a PR body, an issue body, a comment, or a review (also `gh api`) | STE errors, and the length when the config gives a limit | The hook stops the command and gives the reason to Claude. |
| After Claude changes a file that `files` names | The STE errors that the change adds | The hook gives the errors to Claude. It cannot stop the edit. |
| Before `git commit` | The STE errors that the change adds to each changed file that `files` names | The hook stops the commit. |

These rules apply:

- **A change can keep old errors.** The hook compares an edited record with the record on GitHub, and a changed file with the file at `HEAD`. It stops only the errors and the length that the change adds. Thus you can use the hook in a repo with old text.
- **Only an error stops a command.** The linter also gives a `check` when a person must decide. A `check` stops nothing.
- **The hook does not examine** code blocks, block quotes, HTML comments, and the attribution line of Claude Code.
- **The hook must read the text.** It stops a `gh` command when the body comes from a pipe, from `--fill`, or from a shell variable that it cannot resolve. It tells Claude to write the body to a file and use `--body-file`.
- **A missing dictionary or an incorrect config stops the record.** The message tells Claude to stop and tell you.
- **An internal error of the hook stops nothing.** A defect in the hook must not stop your work.

The hook examines a `gh` command when the shell is in the repo, or in a worktree of it. To examine a command from a different directory (`gh -R owner/repo …`), give the path of the checkout in `~/.config/sternly/repos.json`:

```json
{ "owner/repo": "/path/to/the/checkout" }
```

## Use the linter by hand

With the plugin, `sternly` is on the `PATH` of the Bash tool of Claude Code. In a terminal, use `bin/sternly` of your clone.

```
sternly lint docs/guide.md --brief
sternly lint new.md --base old.md
sternly check pr-body body.md
```

- `lint` checks Markdown files. In a repo with a `.sternly.json`, it uses the term lists and the glossary of the config. `--json` gives the result as JSON. `--base` shows only the errors that the new file adds.
- `check` tells you if the hook lets `gh` send the text. The kinds are `pr-body`, `issue-body`, `comment`, and `closing`.

Each finding gives the line, the rule of the standard, and one of two severities:

- `error`: the text breaks a rule. For a word that is not approved, the linter prints the approved alternatives.
- `check`: a person must decide. Examples are a passive verb and a word that is not in the dictionary.

The exit code is 0 for no error, 1 for one error or more, and 2 for incorrect input.

## Limits

- **No error does not prove STE.** The linter finds each word in the dictionary, counts words, and finds some verb forms. It does not know the meaning of a word or its part of speech in a sentence. For example, "writes" as a noun gets no error, because WRITE is an approved verb.
- On the examples of the dictionary of the standard, the linter gives no error for 92.6% of the STE examples, and gives an error for 86.6% of the examples that are not STE (99.9% get a finding). `sternly/validate_examples.py` does this measurement with your dictionary.
- The hook cannot see a `gh` command in a script file, and it does not examine `gh api graphql`.
- The hook runs only in Claude Code. A commit or a `gh` command from your terminal gets no check.
- CI cannot run the linter on your text, because the dictionary cannot go into a repo.

## Tests

```
python3 tests/run_tests.py
```

The tests need only git and Python. They use a very small test dictionary and a `gh` that reads from a file. They send nothing to GitHub.

## License

MIT. See [LICENSE](LICENSE).

ASD-STE100 is a copyright and a trademark of ASD, the AeroSpace, Security and Defence Industries Association of Europe. This project is not a product of ASD, and ASD did not examine or approve it.
