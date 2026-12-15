# Configuration

`.sternly.json` is at the top level of the repo. `/sternly:setup` writes it, and you can change it. All keys are optional.

## The config

| Key | With no value | Meaning |
|---|---|---|
| `terms` | no term list | Your term lists. Paths start at the top level of the repo. |
| `glossary` | no glossary | Markdown files. Each bold term of four words or fewer is a technical name. |
| `glossary-exclude` | none | Bold texts of the glossary files that are not technical names, for example a word that is bold for emphasis. |
| `records.kinds` | all types | The types of `gh` text that the hook checks: `pr-body`, `issue-body`, `comment`. |
| `records.limits` | no limit | The largest number of words for each type. `sternly init` writes 500, 400, and 120. |
| `records.titles` | `false` | Check the titles of PRs and issues. |
| `records.closing-comment-lines` | no limit | The largest number of lines in the comment of `gh issue close --comment`. |
| `records.unlimited-title-prefixes` | none | An issue has no word limit when its title starts with one of these texts. |
| `records` | on | `false` stops the check of all `gh` commands. |
| `files` | no file | The Markdown files that the hook checks. See [Which files the hook checks](#which-files-the-hook-checks). |
| `commit-messages` | `false` | Check the message of each commit. |
| `level` | `standard` | How strict the linter is. See [Levels](#levels). |
| `rule-levels` | none | A level for one rule. See [Levels](#levels). |
| `dictionary` | your user folder | A different path for the dictionary. A relative path starts at the first worktree that `git worktree list` gives, so each worktree uses the same file. The environment variable `STERNLY_DICTIONARY` gives a path for all repos. |

An empty config, `{}`, puts the STE check on each `gh` record and does nothing more.

[`examples/sternly.json`](../examples/sternly.json) is a full example.

## Which files the hook checks

`files` is a list of groups. A file gets the values of the first group that has its path.

```json
"files": [
  { "paths": ["docs/adr/*.md"], "mode": "block", "limit": 600,
    "rules": ["no-dated-notes", "no-issue-pointers", "open-list-last"] },
  { "paths": ["docs/**/*.md"], "exclude": ["docs/archive/**"], "mode": "report" }
]
```

- `paths` and `exclude` are globs. `*` and `?` stay in one folder. `**/` is zero or more folders. A text in the list, for example `"docs/*.md"`, is a group with that path.
- `mode` is `block` (the default) or `report`. In the two modes, the hook tells Claude the errors after each edit. Only `block` stops a commit.
- `limit` is the largest number of words in a file of the group. With no `limit`, a file has no largest number. The hook does not count the text that it does not examine. A file that was longer at `HEAD` can keep its length, but a change cannot make it longer.
- `rules` is a list of the house rules for the group. They are for a document that gives only the text that is applicable at this time, for example a decision record.

| House rule | What it stops |
|---|---|
| `no-dated-notes` | A paragraph with a date label, for example `**Change 2026-11-23.**` or `**Amended …**`. Change the text where it is. |
| `no-issue-pointers` | A pointer to an issue, a PR, or a comment (`#12`, a GitHub URL), but not in an item of the Open list. |
| `open-list-last` | More than one `## Open` list, or text after it that is not one of its items. |

## Levels

| `level` | Words that are not approved | Sentence length, tenses, contractions, lists | A name that is not in the dictionary |
|---|---|---|---|
| `lite` | check | error | check |
| `standard` | error | error | check |
| `strict` | error | error | error |

Only an `error` stops a command. `rule-levels` gives `error`, `check`, or `off` to one key. For that key, it replaces the level.

```json
"level": "lite",
"rule-levels": { "6.3": "check", "contraction": "off" }
```

A key is a rule number of the standard (`6.3`, `1.12`, `GR-7`) or a type, and `sternly lint` shows the two for each error. A section number alone, for example `3`, is not a key. A key that is not known makes the config incorrect. The message gives each type, and the nearest known key if there is one.

## The term list

STE lets you add the technical names of your project. A term list has one name on each line and a tab between the fields:

```text
Postgres	TN rule 1.5 category 19	database system
deploy	TV rule 1.12 category 2	to install a version on a server
```

- The category starts with `TN` for a technical noun or `TV` for a technical verb. The remainder is for the reader: give the rule and the category of the standard that let you use the name. `sternly categories` prints the categories.
- A term with no capital letter agrees with each mix of capital letters. A term with a capital letter agrees only with that capital letter.
- A term can have more than one word. The plural and the possessive of its last word agree too.

Add a new name in the PR that first uses it. The hook reads the config and the term list of the branch of the PR.

The dictionary has only a small number of software words. The [term list of this repo](ste-terms.tsv) has a group of software names, for example "repo", "hook", and "run". You can copy the lines that your project uses.

Do not add a word of general English that is not approved. Replace it in the text. A term list that has such words makes the check worth nothing.

## A `gh` command from a different directory

The hook examines a `gh` command when the shell is in the repo, or in a worktree of it. For a command from a different directory (`gh -R owner/repo …`), give the path of the checkout in `~/.config/sternly/repos.json`:

```json
{ "owner/repo": "/path/to/the/checkout" }
```
