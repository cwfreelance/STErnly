---
name: ste
description: Write text that passes the STErnly check of Simplified Technical English (ASD-STE100). Use before you write a PR body, an issue, a comment, or a document in a repo that has a .sternly.json file, and when the STErnly hook refuses a command or reports errors in a file.
---

# Write in Simplified Technical English

The repo has a `.sternly.json` file. A hook checks each PR body, issue, and comment before `gh` sends it, and each Markdown file that the config names. Write the text correctly the first time.

## The rules

- Write short sentences. A description has 25 words or fewer. An instruction has 20 words or fewer.
- Put one topic in a sentence. Put six sentences or fewer in a paragraph.
- Write an instruction as a command: "Run the tests."
- Use the active voice. Say who or what does the action: "The hook stops the command."
- Use the simple tenses: present, past, and future. Do not use "has been" or "is doing".
- Do not use contractions. Write "do not", not "don't".
- Do not use a verb that ends in -ing. Write "when you run the tests", not "when running the tests".
- Do not use semicolons. Make two sentences.
- Use the words of the dictionary, with their approved meaning and part of speech. Use one word for one meaning.
- When a word is not approved, use the approved alternative that the linter gives.
- A technical name (the name of a product, a file, a command, a field) is permitted when the term list or the glossary has it. Put code, paths, and commands in backticks.

## The workflow

1. Before you use a word that you are not sure of, check it:
   `sternly word <word>` or `sternly word "<phrase>"`.
   Exit code 0: approved or claimed. Exit code 1: use the alternative that it gives, or add a technical name to the term list.
2. Write the body of a PR, an issue, or a comment to a file. Do not use a heredoc, a pipe, or a shell variable.
3. Check the file before you send it:
   `sternly lint <file> --brief`
   For a GitHub record, also check the length: `sternly check <pr-body|issue-body|comment> <file>`.
4. Send the file with `--body-file <file>`, for example `gh pr create --title "..." --body-file <file>`.
5. When the text needs a new technical name, add it to the term list of the config (usually `docs/ste-terms.tsv`) in the same PR. One line: `term<TAB>category<TAB>note`. The category starts with `TN` (technical noun) or `TV` (technical verb). Add only a real name, not a common word that the dictionary does not approve.

## When the hook refuses

- Read the message. It gives the line, the rule, and the approved alternatives.
- Correct the text in the file. Do not change the meaning. Then send the command again.
- A `check` is not an error. Examine it, but it does not stop the command.
- When the record is too long, make it shorter. Remove repeated text and put the details in a linked file.
- When the hook cannot read the body, write the body to a file and use `--body-file`.
- When a message of the hook or of `sternly` says that the dictionary is not there, stop. Tell the user to type `/sternly:setup`: that skill makes the dictionary from the PDF of the standard. Only the user can start it.
- When the message says that the config is not correct, stop and tell the user.
- In these two cases, do not try to go around the hook.
- If `sternly` is not on the `PATH`, use `${CLAUDE_PLUGIN_ROOT}/bin/sternly`.
