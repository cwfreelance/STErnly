---
name: setup
description: Set up STErnly in this repo. Claude reads the Markdown files, asks which of them the hook must check, and writes .sternly.json and a term list.
disable-model-invocation: true
---

# Set up STErnly in a repo

Work at the top level of the git repo. A step is complete when its "Done when" line is true. If `sternly` is not on the `PATH`, use `${CLAUDE_PLUGIN_ROOT}/bin/sternly`.

## 1. Make sure that setup can run

- `git rev-parse --show-toplevel` gives the current directory.
- `sternly word test` exits with 0 or 1. Exit code 2 means that the dictionary is missing. Only the user has the PDF of the standard: tell the user to do step 2 of "Get started" in the README of STErnly, and stop.
- The repo has no `.sternly.json`. If it has one, setup writes over nothing: show the file to the user, ask what to change, change only that in the file, run `sternly word test` to make sure that the config is correct (exit code 2 means that it is not), and stop.

Done when: the dictionary is there and the repo has no `.sternly.json`.

## 2. Survey the repo

Read only. Run `git ls-files '*.md'` and make three lists:

- each top-level folder that has Markdown files, with the number of files
- the Markdown files at the top level
- the glossary files: `GLOSSARY.md`, `CONTEXT.md`, or a file with `glossary` in its name, when the file defines terms in bold (`**Term**`). Read the file to make sure. For each glossary file, list the bold texts that are not terms: the file gives no definition for them, for example a word that is bold for emphasis.

The survey has only the files that git tracks. When it has no Markdown file, tell the user, and in step 3 offer `docs/**/*.md` and `**/*.md` for the files that come later.

Done when: you can name each folder, each top-level file, and each glossary file, or you know that the repo has none.

## 3. Ask the user

Ask the questions in one round, with the question tool when you have one. Put your recommendation first and give the cause in a few words.

1. **Which Markdown files does the hook check?** Offer the folders and files of the survey as globs: `docs/**/*.md` for a folder, `*.md` for the top level, `**/*.md` for all. Recommend the documents that persons or agents read. Generated files, changelogs, and text from other projects stay out. "None" is a correct answer: the hook then checks only the `gh` records.
2. **What does an error do?** `report`: the hook tells Claude after each edit. `block`: the hook also stops `git commit`. In the two modes, only an error that a change adds counts, so old text can stay. Recommend `report` for a first setup.
3. **How strict is the check?** `standard`: a word that is not approved is an error. `lite`: such a word is only a check, and sentence length and grammar stay errors. `strict`: each name that is not in the dictionary must also be in the term list. Recommend `standard`.
4. For each glossary file of the survey: **Is this file a glossary for the check?** Each bold text of four words or fewer in the file becomes a technical name, and the check always accepts it. When the file has bold texts that are not terms, start the question with a warning that names them: the check would accept these words in each text. Then offer:
   - Use the file, but not these texts. The config lists them in `glossary-exclude`. Recommend this.
   - Use the file as it is.
   - Do not use the file.

   Tell the user that a bold word that comes into the file later becomes a term too, until it is in `glossary-exclude`.

Done when: the user gave an answer to each question.

## 4. Write the config

Show the user the command, then run it:

```sh
sternly init --files '<glob>' --mode <mode> --level <level> --glossary <file> --glossary-exclude '<text>'
```

- Give `--files` one time for each glob. For "None", give `--no-files` and no `--mode`.
- Give `--glossary` one time for each file that the user accepted. When the user accepted none, give `--no-glossary`.
- Give `--glossary-exclude` one time for each bold text that the user excluded.
- `standard` is the default level, so the config has no `level` key for it.

Done when: the output has "Wrote .sternly.json" and "Wrote docs/ste-terms.tsv".

## 5. Propose the term list

`docs/ste-terms.tsv` has the candidates: the words of the Markdown files that are not in the dictionary. Each candidate is a comment line with its number of uses and the first place where it occurs. Put each candidate in one group:

- **Technical name.** A noun that one of the categories of `sternly categories` permits. Give it that category and a note of a few words that tells what it is. Keep two lists:
  - **Names**: a product, a company, a tool, a protocol, a file format, a command, or an object that the project defines.
  - **Nouns of the field**: a general noun of the technical field, such as `endpoint`, for which `sternly word` gives no approved alternative.
- **Common word.** A general English word. Its place is the text, with an approved word, and `sternly word <word>` gives the alternatives that the dictionary has. A term list that approves common words makes the check worth nothing.
- **Not sure.** Read the first place of the word. If the group is still not clear, the word is in this group.

Show the names and the nouns of the field as two tables (term, category, note) and the common words as a list. Ask the user about each table: approve it, change it, or approve nothing. Then change `docs/ste-terms.tsv`:

- An approved name: remove the `# ` and write the three fields, with a tab between them. Example: `Postgres<TAB>TN rule 1.5 category 19<TAB>database system`. A technical verb starts with `TV rule 1.12 category`.
- A common word: delete the line.
- A word of the group "Not sure": the comment line stays.
- When no candidate line stays, delete the three comment lines of the header that tell about the candidates.

Done when: each candidate line is approved by the user, deleted, or a comment, and `sternly word test` exits with 0 or 1. Exit code 2 means that the config or the term list is not correct.

## 6. Report

When the hook checks files that are there, run `sternly lint <files> --brief` on them. Tell the user:

- the files that the hook checks, the mode, the level, the glossary files, and the bold texts that `glossary-exclude` has
- the number of approved terms, and the words of the group "Not sure"
- the number of errors in the checked files at this time, or that no checked file is there. The errors can stay: the hook stops only an error that a change adds.
- the next step: commit `.sternly.json` and `docs/ste-terms.tsv`

The commit and the correction of old text are for the user to request.
