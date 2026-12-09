"""Test data: a very small dictionary, and a `gh` that reads records from a file.

The dictionary here is NOT the dictionary of ASD-STE100. It has the same structure as the file that
build_dictionary.py makes, with a few common words and with meanings written for these tests, so
that the tests can run with no copy of the standard. Do not use it to check real text.
"""
import json
import os
import stat


def entry(headword, pos, approved=True, forms=(), alternative=None):
    return {
        "headword": headword, "key": headword.lower(), "pos": pos, "pos_all": [pos], "approved": approved,
        "forms": list(forms), "forms_note": None, "meaning": "(test data)" if approved else None, "meanings": [],
        "alternatives": ([{"text": alternative, "words": [], "for_restricted_meaning": False, "examples": []}]
                         if alternative else []),
        "help": [], "ste_examples": [], "non_ste_examples": [], "sub_rows": [], "page": 0, "page_end": 0,
        "approved_example": None, "not_approved_example": None,
    }


ENTRIES = [
    entry("THE", "art"), entry("A", "art"), entry("THIS", "adj"), entry("EACH", "adj"), entry("NEW", "adj"),
    entry("GOOD", "adj"), entry("SHORT", "adj"), entry("IT", "pron"), entry("THEY", "pron"),
    entry("AND", "conj"), entry("AT", "prep"), entry("IN", "prep"), entry("BEFORE", "prep"),
    entry("BE", "v", forms=["IS", "WAS", "BEEN"]), entry("HAVE", "v", forms=["HAS", "HAD", "HAD"]),
    entry("SHOW", "v", forms=["SHOWS", "SHOWED", "SHOWED"]), entry("READ", "v", forms=["READS", "READ", "READ"]),
    entry("MUST", "v"), entry("MAKE SURE", "v", forms=["MAKES SURE", "MADE SURE", "MADE SURE"]),
    entry("TEST", "n"), entry("RESULT", "n"), entry("LINE", "n"), entry("DAY", "n"), entry("HOUR", "n"),
    entry("START", "n"), entry("END", "n"), entry("USER", "n"),
    # Words that these tests use as errors.
    entry("now", "adv", approved=False, alternative="AT THIS TIME"),
    entry("swap", "v", approved=False, alternative="REPLACE (v)"),
]


def write_dictionary(path):
    path.write_text(json.dumps({
        "source": "STErnly test data. This is not the dictionary of ASD-STE100.",
        "entries": ENTRIES, "parse_problems": [],
        "categories": {"technical_nouns": [{"category": "1", "title": "Names of test data", "page": 0, "examples": []}],
                       "technical_verbs": [{"category": "1 a)", "title": "Verbs of test data", "page": 0, "examples": []}]},
    }))


FAKE_GH = r'''#!/usr/bin/env python3
"""A `gh` for the tests: `gh api <path> --jq <filter>` reads the JSON file that FAKE_GH_DATA names."""
import json, os, sys
data = json.load(open(os.environ["FAKE_GH_DATA"]))
a = sys.argv[1:]
if len(a) != 4 or a[0] != "api" or a[2] != "--jq" or a[1] not in data:
    sys.exit(1)
record, jq = data[a[1]], a[3]
if jq == 'has("pull_request")':
    print("true" if "pull_request" in record else "false")
else:
    for key in jq.strip(".").split("."):
        record = record.get(key) if isinstance(record, dict) else None
    print("" if record is None else record)
'''


def write_fake_gh(bin_dir, records):
    """Put a `gh` in bin_dir. It answers from `records`: API path -> object. Returns the data file."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    gh = bin_dir / "gh"
    gh.write_text(FAKE_GH)
    gh.chmod(gh.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    data = bin_dir / "gh-data.json"
    data.write_text(json.dumps(records))
    return data
