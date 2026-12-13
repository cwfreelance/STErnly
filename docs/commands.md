# Commands

With the plugin, `sternly` is on the `PATH` of the Bash tool of Claude Code. In a terminal, use `bin/sternly` of your clone.

| Command | What it does |
|---|---|
| `sternly lint FILE.md` | Checks Markdown files with the config of the repo. `--brief` gives only the findings, `--json` gives JSON, and `--base OLD.md` gives only the errors that the new file adds. |
| `sternly word WORD` | Tells if a word is approved, and gives the approved alternatives if it is not. Claude can use it before it writes a word. |
| `sternly check KIND FILE` | Tells if the hook lets `gh` send the text. The types are `pr-body`, `issue-body`, `comment`, and `closing`. |
| `sternly check file FILE.md` | Tells each error of a Markdown file of the repo, also the errors that it had before. It gives the number of words and the `limit`. |
| `sternly categories` | Prints the categories of technical nouns and technical verbs of the standard, for the term list. |

Each finding gives the line, the rule of the standard, and a severity. An `error` breaks a rule. A `check` is for a person: for example, a passive verb can be correct. The exit code of `lint` is 0 for no error, 1 for one error or more, and 2 for incorrect input or an incorrect config.

On the command line of `sternly lint`, `--terms`, `--glossary`, or `--dictionary` replaces each term list, the glossary, and the dictionary of the config. `--level` or `--rule KEY=LEVEL` replaces the `level` and the `rule-levels` of the config. `sternly --help` tells more about each command.

## The skills

| Skill | What it does |
|---|---|
| `/sternly:setup` | Makes the dictionary, the config, and the term list of a repo. If the repo has a `.sternly.json` from a different person, setup keeps it, and changes in it only what you tell it to change. |
| `/sternly:rewrite FILES` | Writes each file again until the check finds no error, keeps each fact, and shows you what changed. A number after the files, for example `400`, is the largest number of words for each file. |
| `ste` | Tells Claude how to write text that has no error. Claude loads it before it writes in a repo that has a `.sternly.json`. |

The dictionary goes to `~/.local/share/sternly/dictionary.json` (or `$XDG_DATA_HOME/sternly/`). One dictionary is sufficient for all the repos on the computer. Do not commit it and do not give it to other persons.

## In a terminal

Each step of the setup also works with no Claude Code:

```sh
git clone https://github.com/cwfreelance/STErnly
STErnly/bin/sternly build-dictionary /path/to/ASD-STE100_ISSUE9.pdf
```

- **`sternly build-dictionary PDF`** makes the dictionary. It prints `4 parse problems`. They are usual for Issue 9, and the four entries are in the dictionary. Only this command uses [PyMuPDF](https://pymupdf.readthedocs.io). When your Python does not have it, [uv](https://docs.astral.sh/uv/) gets it for that one run. With no `uv` on the `PATH`, a virtual environment in a temporary folder gets it. The command installs nothing in your Python.
- **`sternly init`**, at the top level of a repo, writes `.sternly.json` when the repo has none. It adds each folder that has Markdown to `files`, in the mode `report`. `--files`, `--mode`, `--level`, and `--glossary` give different values. `--dry-run` writes nothing.
- **The term list of `sternly init`** is the first file of `terms` (`docs/ste-terms.tsv` in a new config). When the file is not there, `init` writes it. The file has the words of your Markdown files that are not in the dictionary, most frequent first, each as a comment line. Remove the `# ` from each technical name of your project. When the file is there, `init` does not change it: it prints those lines for you to copy.
- **`sternly install-git-hook`** writes the `pre-commit` and `commit-msg` hooks of the repo, which do the same checks for a commit from your terminal. It does not change a hook file of yours: it prints the line to add. The line has the path of the plugin. After an update moves the plugin, do the command again: it replaces its line.
