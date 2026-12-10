---
name: rewrite
description: Rewrite Markdown files that are there already, for example decision records, until they pass the STErnly check and are in their word limit. Claude keeps each fact and shows you what changed.
argument-hint: "[files or globs] [word limit]"
disable-model-invocation: true
---

# Rewrite files that are there already

The hook stops only an error that a change adds, so a file keeps the errors and the length that it had. This skill removes them. The rewrite keeps each **fact** of a file. A fact is a decision, a cause, a result, a condition, a number, a date, a name, a link, or a code block. The checker does not know the meaning of a sentence. You keep the meaning, and the user makes sure of it at the end.

Work at the top level of the git repo. A step is complete when its "Done when" line is true. If `sternly` is not on the `PATH`, use `${CLAUDE_PLUGIN_ROOT}/bin/sternly`.

The arguments of the user: $ARGUMENTS

## 1. Find the files

- The repo has a `.sternly.json`, and `sternly word test` exits with 0 or 1. If one of the two is not true, tell the user to type `/sternly:setup`, and stop.
- The arguments give paths or globs: `git ls-files -- <paths>` gives the list of files. With no path in the arguments, ask the user which files.
- `git status --porcelain -- <files>` prints nothing. Then the diff at the end shows only the rewrite. If a file has a change, ask the user to commit the change or to remove the file from the list.

Done when: you have a list of tracked Markdown files, and none of them has a change that is not in a commit.

## 2. Measure

Run `sternly check file <file>` for each file. The first line of the output gives the number of STE errors, the number of words, and the limit of the file.

The **target** of a file is its largest number of words. Use the first of these that is there:

1. The number in the arguments.
2. The limit that `sternly check file` prints.
3. No target. The rewrite then removes the text that gives a fact a second time, and no number stops it.

Show one table to the user: file, errors, words, target. For a list of more than three files, the user must accept the list before you continue.

Done when: the user saw the table, and accepted a list of more than three files.

## 3. Rewrite one file at a time

For a list of more than three files, rewrite the first file and show its diff to the user. Continue when the user accepts the result.

1. Read the file and write the list of its facts.
2. Write the text again:
   - Write by the rules of the `ste` skill of this plugin.
   - Give each fact one time, in the section where a reader looks for it.
   - Text that tells how the persons came to a decision stays only when it is a cause of the decision.
   - Keep the file name, the front matter, the code blocks, the block quotes, and the links as they are. Keep the sequence, the levels, and the text of the headings. A template, a tool, or a link can use them.
   - When a heading has an error, for example the heading `Consequences` of a decision record, put it in the list of questions. Change the text of a heading only when the user accepts the new text.
   - When a sentence can have two meanings and the file does not tell which is correct, keep the sentence. Put it in a list of questions, and ask the user the questions of a file at one time.
   - For a word that is not in the dictionary, `sternly word <word>` gives the approved alternatives. Replace a word of general English. Keep a technical name, and put it in the list of step 4.
3. Run `sternly check file <file>`. `sternly lint <file> --brief` gives each error with its line. Correct the text and do this step again until the file has no error and is in its target. Correct a `check` of the linter when the correction is clear, for example a passive verb.
4. Compare the new text with the list of facts. Put back each fact that is not there.

Four things can stay in a file. Put each one in the report, with its cause:

- An error that only a new technical name removes. Step 4 removes it.
- An error in a heading that the user keeps.
- An error that you cannot correct without a change of the meaning.
- A length above the target, when each sentence that stays gives a fact.

Done when, for each file: `sternly check file <file>` exits with 0. The number of words is not above the target. Each fact of the list is in the new text. When one of the three is not true, the report names the thing that stays.

The hook lets a file keep an error or a length that it had at `HEAD`, so a thing that stays does not stop the commit of the rewrite.

## 4. Propose the technical names

A technical name is a noun that a category of `sternly categories` permits. Examples are a tool, a protocol, a file format, a command, and an object of the project. A word of general English is not a technical name: replace it in the text.

Show the names as one table (term, category, note). The user can accept the table, change it, or accept nothing. Add each accepted name to the first file of `"terms"` in `.sternly.json`. A line has a tab between its three fields: `Postgres<TAB>TN rule 1.5 category 19<TAB>database system`. Replace each name that the user did not accept. Then run `sternly check file` again on each file that has one of the names.

Done when: each name of the list is in the term list because the user accepted it, or is not in the text. With no name in the list, this step is complete.

## 5. Report

Tell the user:

- One table: file, errors before and after, words before and after, target.
- For each file: each thing that stays, with its cause, and each question that has no answer.
- For each file: each fact that you moved to a different section.
- The names that you added to the term list.
- The output of `git diff --stat -- <files>`. The user must read the diff: the checker examines words and the structure of sentences, and only a person knows if each fact is correct.
- How to keep the limit, when the arguments gave a number and the config has no limit for these files. The user adds `"limit": <number>` to the item of `"files"`, and the hook then keeps each file in that limit.

Done when: the user has the report. The commit is for the user to request.
