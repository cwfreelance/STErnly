---
name: setup
description: Set up STErnly on this computer and in this repo. Claude makes the dictionary from your PDF of the standard when it is not there, asks which Markdown files the hook must check, writes .sternly.json and a term list, and offers the commit and the git hooks.
disable-model-invocation: true
---

# Set up STErnly

Work at the top level of the git repo. A step is complete when its "Done when" line is true. If `sternly` is not on the `PATH`, use `${CLAUDE_PLUGIN_ROOT}/bin/sternly`.

## 1. Examine the computer and the repo

- At the top level of a git repo, `git rev-parse --show-toplevel` gives the current directory.
- Run `sternly word test`. Read the exit code and the output:
  - 0 or 1: the dictionary is there.
  - 2, and the output starts with `sternly: the dictionary is not there (<path>)`: the dictionary is missing. Keep the path for step 2.
  - 2, and a different output: the config, or a file that it names, is not correct.
- Look for `.sternly.json` at the top level of the repo.

Then go on:

- Dictionary missing: do step 2 first. A repo is not necessary for it.
- `git rev-parse` gives an error or a different directory: setup cannot write a config here. Tell the user to start Claude Code at the top level of the repo, and to type `/sternly:setup` there. Stop.
- The repo has a `.sternly.json`: do step 3, then step 8. Step 3 can send you to step 7 first.
- The repo has no `.sternly.json`: do steps 4 to 8.

Done when: you know which of the three results `sternly word test` gave, and if the repo has a `.sternly.json`. You also know if the current directory is the top level of a git repo.

## 2. Make the dictionary

Do this step only when the dictionary is missing. The dictionary comes from the PDF of ASD-STE100 Issue 9, and only the user can get that PDF.

1. Look for the PDF:

   ```sh
   find ~/Downloads ~/Desktop ~/Documents -maxdepth 3 -iname '*ste*100*.pdf' 2>/dev/null
   ```

   Each output line is a path. The exit code is 1 when one of the folders is not there: the output is correct all the same.
2. Ask the user which file is the PDF of Issue 9, with the question tool when you have one. Offer each path of the output, put first a path that has `9` in its file name, and offer "I do not have the PDF". The user can also type a different path. When the output is empty, tell the user that you found no PDF, and ask for its path.
3. When the user has no PDF, tell the user:
   - Get ASD-STE100 Issue 9 from https://www.asd-ste100.org/STE_downloads.html. ASD sends it free of charge after you complete a form.
   - Only Issue 9 works. A different issue has a different page layout.
   - Tell me when the file is on this computer.

   Then wait for the answer of the user. When the user tells you that the file is there, do this step again from sub-step 1.
4. Run the command with the path of the PDF, and with the path in the message of `sternly word test`:

   ```sh
   sternly build-dictionary '<PDF>' --out '<path>'
   ```

   It takes less than a minute. When Python has no `pymupdf`, the first output line tells that uv or a virtual environment gets it for this one run. This can need a network connection, and it installs nothing in the Python of the user.
5. Read the result:
   - Exit code 0, a line `wrote <path>`, and the line `4 parse problems`: correct. The 4 parse problems are normal for Issue 9, and their entries are in the dictionary.
   - `Failed to open file`, `this file is not Issue 9, or it is not complete`, or `table header not found`: the file is not the PDF of Issue 9. Tell the user, and do this step again from sub-step 2.
   - `did not get pymupdf` or `did not make a virtual environment`: show the message to the user. It tells the cause and what to do. Stop.
   - A different error: show the output to the user, and stop.
6. Run `sternly word test` again.

Done when: `sternly word test` exits with 0 or 1, or with 2 and a message that is not about the dictionary.

## 3. A repo that has a config

Setup writes over nothing. A colleague can have done the setup, and only the dictionary was missing on this computer.

- Show `.sternly.json` to the user and ask what to change. Change only that in the file. "Nothing" is a correct answer.
- Run `sternly word test` to make sure that the config is correct. Exit code 2 with a message that is not about the dictionary means that the config is not correct: show the message to the user, and ask what to change.
- When the message is about the dictionary, do step 2.
- Find the term list of the repo: the first file of `terms` in the config. Its name can be different from `docs/ste-terms.tsv`. Then:
  - The config has no `terms`: the repo has no term list. Tell the user. Make one only when the user tells you to: add `"terms": ["docs/ste-terms.tsv"]` to the config, then run `sternly init` and do step 7.
  - The file is not there: the hook stops each command while the config names a file that is not there. Tell the user, and run `sternly init`. It writes the file with the candidates, and it does not change the config. Do step 7.
  - The file is there: offer to look for new technical names. When the user accepts, run `sternly init`. It changes no file. It prints the candidates that no term list and no glossary of the config has. Do step 7 with these lines.
- When `terms` or `glossary` names a different file that is not there, tell the user. `sternly init` does not write that file.

Done when: `sternly word test` exits with 0 or 1, and each file that `terms` and `glossary` name is there. Then do step 8.

## 4. Survey the repo

Read only. Run `git ls-files '*.md'` and make three lists:

- each top-level folder that has Markdown files, with the number of files
- the Markdown files at the top level
- the glossary files: `GLOSSARY.md`, `CONTEXT.md`, or a file with `glossary` in its name, when the file defines terms in bold (`**Term**`). Read the file to make sure. For each glossary file, list the bold texts that are not terms: the file gives no definition for them, for example a word that is bold for emphasis.

The survey has only the files that git tracks. When it has no Markdown file, tell the user, and in step 5 offer `docs/**/*.md` and `**/*.md` for the files that come later.

Done when: you can name each folder, each top-level file, and each glossary file, or you know that the repo has none.

## 5. Ask the user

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

## 6. Write the config

Show the user the command, then run it:

```sh
sternly init --files '<glob>' --mode <mode> --level <level> --glossary <file> --glossary-exclude '<text>'
```

- Give `--files` one time for each glob. For "None", give `--no-files` and no `--mode`.
- Give `--glossary` one time for each file that the user accepted. When the user accepted none, give `--no-glossary`.
- Give `--glossary-exclude` one time for each bold text that the user excluded.
- `standard` is the default level, so the config has no `level` key for it.

Done when: the output has "Wrote .sternly.json", and "Wrote docs/ste-terms.tsv" or "Did not touch docs/ste-terms.tsv". The second text means that the term list was there before: `sternly init` did not change it, and the output has the candidates.

## 7. Propose the term list

The term list is `docs/ste-terms.tsv`. After step 3, it is the first file of `terms` in the config. When `sternly init` wrote the term list, the candidate lines are in the file. When the term list was there before, the candidate lines are in the output of `sternly init`.

The candidates are the words of the Markdown files that are not in the dictionary. Each candidate is a comment line with its number of uses and the first place where it occurs. Put each candidate in one group:

- **Technical name.** A noun that one of the categories of `sternly categories` permits. Give it that category and a note of a few words that tells what it is. Keep two lists:
  - **Names**: a product, a company, a tool, a protocol, a file format, a command, or an object that the project defines.
  - **Nouns of the field**: a general noun of the technical field, such as `endpoint`, for which `sternly word` gives no approved alternative.
- **Common word.** A general English word. Its place is the text, with an approved word, and `sternly word <word>` gives the alternatives that the dictionary has. A term list that approves common words makes the check worth nothing.
- **Not sure.** Read the first place of the word. If the group is still not clear, the word is in this group.

Show the names and the nouns of the field as two tables (term, category, note) and the common words as a list. Ask the user about each table: approve it, change it, or approve nothing. Then change the term list:

- An approved name: remove the `# ` and write the three fields, with a tab between them. Example: `Postgres<TAB>TN rule 1.5 category 19<TAB>database system`. A technical verb starts with `TV rule 1.12 category`.
- A common word: delete the line.
- A word of the group "Not sure": the comment line stays.
- When no candidate line stays, delete the three comment lines of the header that tell about the candidates.
- When the candidate lines are in the output of `sternly init`, add only the lines of the approved names, at the end of the file.

Done when: each candidate line is approved by the user, deleted, or a comment, and `sternly word test` exits with 0 or 1. Exit code 2 means that the config or the term list is not correct.

## 8. Report, and offer the next steps

When the hook checks files that are there, run `sternly lint <files> --brief` on them. Tell the user:

- the files that the hook checks, the mode, the level, the glossary files, and the bold texts that `glossary-exclude` has
- the number of approved terms, and the words of the group "Not sure"
- the number of errors in the checked files at this time, or that no checked file is there. The errors can stay: the hook stops only an error that a change adds. To remove them, the user types `/sternly:rewrite <files>`.

After step 3 with no step 7, the report has only the first item and the errors.

Then ask one question, with the question tool when you have one. The user can accept each option, all, or none:

- **Commit the setup.** Offer it when setup wrote or changed a file: name the files and the current branch.
- **Write the git hooks.** `sternly install-git-hook` writes the `pre-commit` and `commit-msg` hooks of this clone, so that a commit from a terminal gets the same check as a commit of Claude. The hooks stop a commit only for a file in `block` mode, and for the commit message when the config has `"commit-messages": true`. Recommend it when the config has one of the two. The hooks have the path of the plugin. After an update moves the plugin, the hooks stop each commit, and this command repairs them.

Do only what the user accepted:

- Commit: run `git add <files>`, then `git commit -m "Set up STErnly" -- <files>`. The file names after `--` keep the other staged changes out of the commit. When the config has `"commit-messages": true`, use the message `Set up the check of each change`: the hook checks the message, and the level `strict` does not accept the name STErnly. When a hook stops the commit, show its message to the user.
- Git hooks: run `sternly install-git-hook`. For each hook it prints `wrote <path>`, `replaced the STErnly line of <path>`, `<path> has the STErnly line already`, or `<path> is there already and was not changed` with a line to add. Tell the user the result. The last text is for a hook file that has no STErnly line. Add the line to that file only when the user tells you to.

Done when: you told the user the report and did each next step that the user accepted.
