# The hook

| When | What the hook examines | Result |
|---|---|---|
| Before `gh` sends a PR body, an issue body, a comment, or a review (also `gh api`) | STE errors, the length, and the title if the config tells it to | The hook stops the command and gives the cause to Claude. |
| After Claude changes a file of `files` | The errors that the change adds | The hook gives the errors to Claude. It cannot stop the edit. |
| Before `git commit` | The errors that the change adds to each changed file of a `block` group, and the commit message if the config tells it to | The hook stops the commit. |

- **A change can keep the errors that were there before.** The hook compares an edited record with the record on GitHub, and a changed file with the file at `HEAD`. It stops only the errors and the length that the change adds. Thus you can use STErnly in a repo that has text from before the setup.
- **The hook does not examine** code blocks, HTML comments, trailer lines of a commit message, and the attribution line of Claude Code. In a `gh` record, it also does not examine block quotes. In a Markdown file, it examines them.
- **The hook must read the text.** It stops a command when the text comes from a pipe, from `--fill`, or from a shell variable that it cannot resolve. It tells Claude to write the text to a file and use `--body-file` or `git commit -F`.
- **A missing dictionary or an incorrect config stops the command.** The message tells Claude to stop and tell you. For a missing dictionary, it tells you to type `/sternly:setup`.
- **An internal error of the hook stops nothing.** A defect in the hook must not stop your work.
- **The hook does nothing in a repo that has no `.sternly.json`.**

## When the hook stops a command that is correct

The hook sees only the commands that Claude does. You can always do `git commit` or `gh` in a terminal, or use the GitHub page. There are also these procedures:

- **Stop the check of `gh` records in one repo.** Set `"records": false` in `.sternly.json`.
- **Stop the plugin.** Type `claude plugin disable sternly@sternly` in a terminal, then start a new session. `claude plugin enable sternly@sternly` starts it again.
- **A commit from a terminal.** If the repo has the hooks of `sternly install-git-hook`, they check this commit too. `git commit --no-verify` does not start them.
- **A key or a rule that is not known.** The config can be for a newer version of STErnly. Update the plugin: the [README](../README.md#get-started) gives the commands.
- **A report about an error of the linter.** Put the text that gets the error in a code block or in backticks. The hook does not examine code.

Then [open an issue](https://github.com/cwfreelance/STErnly/issues/new) and tell what the hook stopped.

## A `gh` command from a different directory

The hook examines a `gh` command when the shell is in the repo, or in a worktree of it. For a command from a different directory, see [Configuration](configuration.md#a-gh-command-from-a-different-directory).
