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

Claude writes long text for GitHub: one PR body that it wrote for a project had 2,753 words. Claude also uses words that can have more than one meaning, for example "soon", "should", and "clean up". The agent that reads the text next cannot tell which meaning is correct.

STErnly is a plugin for Claude Code that stops this text before it goes to GitHub or into a commit. It checks the text against [ASD-STE100 Simplified Technical English](https://www.asd-ste100.org/) (STE), and against the word limits that you give. When a change adds an error, `gh` or `git commit` does not run. Claude gets the rule, the line, and the approved words, and writes the text again.

STE is a controlled language that the aerospace industry made for maintenance manuals. Its dictionary has approximately 900 approved words, and each word has one meaning. A sentence has no more than 25 words.

The check uses the full dictionary of ASD-STE100 Issue 9, not a prompt with a summary of the rules. Thus it gives the same result each time. ASD-STE100 has a copyright, and this repository has no text of the standard. STErnly makes the dictionary file one time, on your computer, from your own PDF.

<!-- demo video -->

## Before and after

A line of a spec, before:

```text
When a user's export is no longer needed, the system should clean it up at some point later,
though it could still be kept for now if another job is already using it.
```

The check gives 12 errors for this line. The line does not tell when the system erases the export, or if the system must erase it.

The same line in STE:

```text
The system erases an export 7 days after the export date.
If a task uses the export, the system does not erase it.
```

The length changes too. With STErnly, a PR body of the same project had 317 words, not 2,753.

This README and the files in [`docs/`](docs/) are in STE. The check finds no error in them, with the config of this repo.

## Get started

You do each step in Claude Code. STErnly is for macOS and Linux. Python 3.9 or a newer version (as `python3`), `git`, and the `gh` CLI are necessary.

1. **Install the plugin.** Then start a new session. The plugin does nothing in a repo that has no `.sternly.json`.

   ```text
   /plugin marketplace add cwfreelance/STErnly
   /plugin install sternly@sternly
   ```

2. **Get the PDF.** Get ASD-STE100 **Issue 9** from the [STE downloads page](https://www.asd-ste100.org/STE_downloads.html). ASD gives it free of charge after you give your data on that page. You get it in approximately one minute. Only Issue 9 works.

3. **Set up a repo.** At the top level of the repo, type:

   ```text
   /sternly:setup
   ```

   Claude does the work, and you make the decisions:

   - Claude makes the dictionary from the PDF. It finds the PDF in `Downloads`, `Desktop`, or `Documents`, or you give the path.
   - You tell Claude which Markdown files the hook checks, what an error does, and how strict the check is.
   - Claude writes `.sternly.json` and a term list. It proposes the technical names of your project, and adds only the names that you accept.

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

A change can keep the errors that were there before: the hook stops only the errors and the length that the change adds. See [The hook](docs/hook.md) for the text that it does not examine.

## With the skills of Matt Pocock

[mattpocock/skills](https://github.com/mattpocock/skills) makes Claude write specs, tickets, and decision records that other agents read. [`examples/sternly.json`](examples/sternly.json) is a config for a repo that uses those skills:

- It gets the technical names from `GLOSSARY.md`.
- It checks each decision record in `docs/adr/`, with a limit of 600 words and the [house rules](docs/configuration.md#which-files-the-hook-checks).
- It gives no word limit to an issue with a title that starts with `Spec:`.

## Limits

- **No error does not prove STE.** The linter finds each word in the dictionary, counts words, and finds some tenses. It does not know the meaning of a word, or if the word is a noun or a verb in its sentence. For example, "writes" as a noun gets no error, because WRITE is an approved verb.
- **The dictionary has only a small number of software words.** For example, "run" and "job" are not approved. Put the names of your field in the term list. The [term list of this repo](docs/ste-terms.tsv) has a group of software names that you can copy.
- **The linter is not always correct.** The dictionary of the standard has examples. The linter gives no error for 92.6% of the STE examples. It gives an error for 86.6% of the examples that are not STE, and a finding for 99.9%. `sternly/validate_examples.py` does this measurement with your dictionary.
- **The hook does not stop an agent that goes around it.** It cannot see a `gh` command in a script file, and it does not examine `gh api graphql`. An agent can also change the config. The message of the hook tells Claude not to do these things, but the hook cannot prevent them.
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
