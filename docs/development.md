# Development

STErnly uses only the standard library of Python. Run the tests:

```sh
python3 tests/run_tests.py && python3 tests/test_levels.py && python3 tests/test_cli.py
```

The tests use only git and Python. They use a very small test dictionary and a `gh` that reads from a file, and send nothing to GitHub. CI runs them on Python 3.9 and 3.13 for each pull request.

This repo has its own `.sternly.json`. The hook checks the Markdown files in `docs/` when your computer has the plugin and the dictionary. It does not check `README.md`, because the first part of that file is not in STE.

```text
bin/sternly               the command line
sternly/
├── ste_lint.py           the linter
├── rule_keys.py          the keys of rule-levels and --rule
├── guard.py              the hook: gh records, edited files, and commits
├── build_dictionary.py   makes the dictionary from your PDF
├── paths.py              the path of the dictionary
├── word.py               sternly word and sternly categories
├── init.py               sternly init
└── validate_examples.py  measures the linter on the examples of the standard
hooks/                    the hook config of the plugin, and its wrapper
skills/setup/             the skill /sternly:setup
skills/rewrite/           the skill /sternly:rewrite
skills/ste/               the skill that tells Claude how to write STE
.claude-plugin/           the plugin manifest, the marketplace manifest, and the icon
docs/                     the documentation, and the term list of this repo
examples/                 an example config and an example term list
tests/                    the tests and their very small dictionary
assets/logo/              the logo
```
