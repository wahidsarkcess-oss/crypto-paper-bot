#!/bin/sh
# Saves the reports back to the project. Prices are never saved (see .gitignore).
set -eu
git config user.name "paper-bot"
git config user.email "paper-bot@localhost"
git add -A .
if git diff --cached --quiet; then echo "Nothing new to save"; exit 0; fi
git commit -q -m "$1"
for n in 1 2 3; do
  if git pull -q --rebase && git push -q; then exit 0; fi
  sleep $((n * 5))
done
echo "Could not save the reports"; exit 1
