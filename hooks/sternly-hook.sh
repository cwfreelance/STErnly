#!/bin/bash
# The Claude Code hook of STErnly: PreToolUse on Bash, PostToolUse on Edit and Write.
# The work is in sternly/guard.py. This wrapper only keeps the other tool calls fast: it starts
# Python only for a command with "gh " or "commit" in it, and for a Markdown file.
in=$(cat)
case "$in" in
  *"gh "*|*commit*|*.md*|*.markdown*) ;;
  *) exit 0 ;;
esac
printf '%s' "$in" | python3 "$(dirname "$0")/../sternly/guard.py"
