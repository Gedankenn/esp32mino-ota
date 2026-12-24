#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
for name in policy stream; do
    cc -std=c11 -Wall -Wextra -Werror -Imain "tests/test_$name.c" "main/$name.c" -o "$work/$name"
    "$work/$name"
done
python3 -m unittest discover -s tests -v
