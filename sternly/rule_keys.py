"""rule_keys.py: the keys of a level. A KEY of --rule KEY=LEVEL (ste_lint.py) and of "rule-levels"
(the config, guard.py) is a type of finding or a rule number of the standard. A different KEY
applies to no finding, so the two files refuse it.

This file is small because the hook reads the config each time that it starts: guard.py imports
this file and not ste_lint.py.
"""
import re

# Each type of finding that ste_lint.py gives. A test (tests/test_levels.py) reads the types in
# ste_lint.py. The test gives an error when a type is not in this list. It also gives an error when
# this list has a type that ste_lint.py does not give.
FINDING_TYPES = (
    "conjunction-that", "contraction", "gender-word", "imperative", "ing-form", "latin-abbreviation",
    "modal-passive", "multi-word-noun", "not-approved", "not-approved-other-pos",
    "not-approved-tn-example", "not-in-dictionary", "paragraph-length", "part-of-speech", "passive",
    "passive-agent", "perfect-tense", "phrasal-verb", "probable-proper-noun", "progressive",
    "restricted-meaning", "semicolon", "sentence-length", "spelling", "unlisted-form", "vertical-list",
)
# The form of a rule number: a rule (6.3, 1.12) or a general recommendation (GR-7). A section number
# alone (3) is not a rule number: no finding has one.
RULE_NUMBER = re.compile(r"\d+\.\d+|GR-\d+")


def is_known_key(key):
    """Return True when KEY is a type of finding or has the form of a rule number."""
    return key in FINDING_TYPES or RULE_NUMBER.fullmatch(key) is not None


def key_problem(key):
    """The text that tells why KEY is not known: the nearest known key, and the types of finding."""
    import difflib
    near = [key.upper()] if is_known_key(key.upper()) else difflib.get_close_matches(key, FINDING_TYPES, n=1)
    return (f'"{key}" is not a type of finding or a rule number (for example 6.3 or GR-7). '
            + (f'The nearest known key is "{near[0]}". ' if near else "")
            + "The types of finding: " + ", ".join(FINDING_TYPES))
