<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo/sternly-lockup-on-dark.svg">
    <img src="assets/logo/sternly-lockup.svg" alt="STErnly" height="80">
  </picture>
</p>

<p align="center"><strong>STErnly makes Claude write like an aircraft maintenance manual: short, and one meaning per word.</strong></p>

<p align="center">A Claude Code plugin. It checks Claude's PR bodies, issues, comments, commits and docs against the controlled English of aerospace manuals.<br>If the text fails, <code>gh</code> or <code>git commit</code> doesn't run, and Claude rewrites it.</p>

<p align="center">
  <a href="https://github.com/cwfreelance/STErnly/actions/workflows/test.yml"><img src="https://github.com/cwfreelance/STErnly/actions/workflows/test.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/cwfreelance/STErnly" alt="MIT license"></a>
  <a href="https://www.python.org"><img src="https://img.shields.io/badge/python-3.9+-3776AB?logo=python&logoColor=white" alt="Python 3.9 or later"></a>
</p>

<p align="center"><a href="#get-started"><strong>Get started</strong></a> · <a href="#why-a-hook">Why a hook</a> · <a href="#limits">Limits</a> · <a href="#documentation">Docs</a></p>

---

https://github.com/user-attachments/assets/ff23bad2-27ca-472e-a81e-91d686a6ab54

Claude writes long. It also leans on words that can be read two ways, like "soon", "should" and "clean up", and the agent that reads the text next has to guess which meaning was meant.

In one real PR, I asked Claude to fix [a playback bug in Audiopost](https://github.com/cwfreelance/audiopost/issues/23). Claude wrote the PR body without STErnly. Then I installed STErnly and had Claude rewrite the same body.

| The PR body | Before | With STErnly |
|---|---:|---:|
| Words | 982 | **498** |
| Longest sentence | 33 words | **22 words** |
| Reading grade (Flesch-Kincaid, approximate) | 5.3 | **4.0** |
| Time words ("now", "already", "later", "still", "yet") | 7 | **1** |
| STE errors | 125 | **0** |

Both versions are in the [edit history of the PR](https://github.com/cwfreelance/audiopost/pull/29). The word counts are the hook's, which skips code blocks and the attribution line.

## Why a hook?

Sometimes Claude decides your rules in `CLAUDE.md` are optional. A hook makes what you want mandatory; it runs every time Claude sends text with `gh`, and on every `git commit`. If Claude tries to send that 982-word draft with STErnly on, `gh` doesn't run. Claude gets this:

![The hook's answer to gh pr create: "sternly: gh did not send this PR body. Length: 982 words. The PR body limit is 500. STE: 125 errors from the checker", then the errors, for example: "now" is not approved; alternatives: AT THIS TIME.](assets/hook-refusal.png)

The message lists the first 12 of the 125 errors, each with the line, the rule and the approved words. Claude fixes the text and sends it again.

- **You set the word limits.** The defaults are 500 words for a PR body, 400 for an issue and 120 for a comment.
- **It fits a repo that already has docs.** The hook stops only the errors a change adds, so the text you already have doesn't block your work.

## One meaning per word

[ASD-STE100 Simplified Technical English](https://www.asd-ste100.org/) (STE) is the controlled language the aerospace industry wrote for maintenance manuals: about 900 approved words, one meaning each, and no sentence over 25 words. It exists so that a reader gets the step right the first time. An agent that reads Claude's spec needs the same.

You aren't locked into those 900 words. STErnly checks against two lists: the dictionary it builds from the ASD-STE100 PDF, and a term list that belongs to your repo. During setup it proposes technical terms from your repo's docs, and you can add your own at any time.

A line from a spec:

```text
When a user's export is no longer needed, the system should clean it up at some point later,
though it could still be kept for now if another job is already using it.
```

It reads fine, but it leaves the reader five questions:

| The line says | The reader has to ask |
|---|---|
| "no longer needed" | How old? |
| "should" | Must or may? |
| "at some point later" | When? |
| "could still be kept" | Who keeps it? |
| "another job" | Which job? |

STErnly finds 12 errors in this line. It can't answer the questions, but it refuses the words that hide them, so someone has to decide. Let's say the answer is 7 days. The same line in STE:

```text
The system erases an export 7 days after the export date.
If a task uses the export, the system does not erase it.
```

The STE version answers all five.

- **Same text, same verdict.** The check looks each word up in the full ASD-STE100 dictionary and in your repo's term list. No model is involved, so the result doesn't change from one run to the next.
- **It runs on its own docs.** Every page in [`docs/`](docs/) passes the check, and this README is written in STE from "Get started" down.

**Note:** ASD-STE100 is copyrighted, so this repo can't include its dictionary. STErnly builds the dictionary once, on your machine, from the PDF that ASD gives away free ([step 2](#get-started)).

## Get started

Each step is in Claude Code. STErnly is for macOS and Linux. Python 3.9 or a newer version (as `python3`), `git`, and the `gh` CLI are necessary.

1. **Install the plugin.** Then start a new session. The plugin does nothing in a repo that has no `.sternly.json`.

   ```text
   /plugin marketplace add cwfreelance/STErnly
   /plugin install sternly@sternly
   ```

2. **Get the PDF.** Get ASD-STE100 **Issue 9** from the [STE downloads page](https://www.asd-ste100.org/STE_downloads.html). It is free of charge. Or look for "ASD-STE100" on the web: the first results give the PDF of ASD. Only Issue 9 works.

3. **Set up a repo.** At the top level of the repo, type:

   ```text
   /sternly:setup
   ```
   1. Claude makes the dictionary from the PDF. It finds the PDF in `Downloads`, `Desktop`, or `Documents`, or you give the path.
   2. You tell Claude which Markdown files the hook checks, if an error stops a commit, and how strict the check is.
   3. Claude writes `.sternly.json` and a term list. It proposes the technical names of your project, and adds only the names that you accept.

Type `/sternly:setup` in each repo that you add. One dictionary is sufficient for all the repos on the computer. Do not commit it and do not give it to other persons.

The text from before the setup keeps its errors. To remove them, type `/sternly:rewrite` and the files, for example `/sternly:rewrite docs/adr/*.md`.

To get a new version of the plugin, type these commands in a terminal. Then start a new session.

```sh
claude plugin marketplace update sternly
claude plugin update sternly@sternly
```

## What the hook does

| When | What the hook examines | Result |
|---|---|---|
| Before `gh` sends a PR body, an issue body, a comment, or a review (also `gh api`) | STE errors, the length, and the title if the config tells it to | The hook stops the command and gives the cause to Claude. |
| After Claude changes a file of `files` | The errors that the change adds | The hook gives the errors to Claude. It cannot stop the edit. |
| Before `git commit` | The errors that the change adds to each changed file of a `block` group, and the commit message if the config tells it to | The hook stops the commit. |

The hook stops only the errors and the length that a change adds. See [The hook](docs/hook.md) for the text that it does not examine.

## If you use the skills of Matt Pocock

This section is optional. STErnly does not use these skills, and no other skill or plugin is necessary.

[mattpocock/skills](https://github.com/mattpocock/skills) is a different project. It makes Claude write specs, tickets, and decision records that other agents read. If your repo uses those skills, [`examples/sternly.json`](examples/sternly.json) is a config that you can copy:

- It gets the technical names from `GLOSSARY.md`.
- It checks each decision record in `docs/adr/`, with a limit of 600 words and the [house rules](docs/configuration.md#which-files-the-hook-checks).
- It gives no word limit to an issue with a title that starts with `Spec:`.

## Limits

- **No error does not prove STE.** The linter finds each word in the dictionary, counts words, and finds some tenses. It does not know the meaning of a word, or if the word is a noun or a verb in its sentence. For example, "writes" as a noun gets no error, because WRITE is an approved verb.
- **The dictionary has only a small number of software words.** For example, "run" and "job" are not approved. Put the names of your field in the term list. The [term list of this repo](docs/ste-terms.tsv) has a group of software names that you can copy.
- **The linter is not always correct.** The dictionary of the standard has examples. The linter gives no error for 92.6% of the STE examples. It gives an error for 86.6% of the examples that are not STE, and a finding for 99.9%. `sternly/validate_examples.py` does this measurement with your dictionary.
- **The hook does not stop an agent that goes around it.** It cannot see a `gh` command in a script file, and it does not examine `gh api graphql`. An agent can also change the config. The message of the hook tells Claude not to do these things, but the hook cannot prevent them. The [open issues](https://github.com/cwfreelance/STErnly/issues?q=is%3Aissue%20is%3Aopen%20label%3Abug) show the other commands that the hook does not examine.
- **The hook does not see text that goes to GitHub through an MCP server.** It examines only `gh` commands and `git commit`.
- CI cannot run the linter on your text, because the dictionary cannot go into a repo.

## Documentation

- [The hook](docs/hook.md): what it examines, what stops a command, and how to go around it.
- [Configuration](docs/configuration.md): the config, the levels, and the term list.
- [Commands](docs/commands.md): `sternly`, the skills, and the setup in a terminal.
- [Development](docs/development.md): the tests and the files of this repo.

## Contributing

Bug reports, ideas, and pull requests are welcome: [open an issue](https://github.com/cwfreelance/STErnly/issues/new). Do not put text of the standard in an issue or a pull request. If your report is about an error of the linter, put the text that gets the error in a code block.

## Credits

- The wordmark is in [Archivo](https://fonts.google.com/specimen/Archivo). The license of the font is the [SIL Open Font License](https://openfontlicense.org).

ASD-STE100 is a copyright and a trademark of ASD, the AeroSpace, Security and Defence Industries Association of Europe. ASD did not make this project, and did not examine it or give approval for it.

## License

[MIT](LICENSE)
