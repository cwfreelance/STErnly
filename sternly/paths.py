"""Where the dictionary is.

ASD-STE100 has a copyright, and its text is not in this repository. build_dictionary.py makes
dictionary.json from your copy of the PDF. The file goes into a folder of your user account, so
one dictionary serves each repo and cannot go into a commit.

The path, in this sequence: the environment variable STERNLY_DICTIONARY, else
$XDG_DATA_HOME/sternly/dictionary.json, else ~/.local/share/sternly/dictionary.json.
"""
import os
import pathlib


def data_dir():
    return pathlib.Path(os.environ.get("XDG_DATA_HOME") or pathlib.Path.home() / ".local" / "share") / "sternly"


DICT_PATH = pathlib.Path(os.environ.get("STERNLY_DICTIONARY") or data_dir() / "dictionary.json").expanduser()
