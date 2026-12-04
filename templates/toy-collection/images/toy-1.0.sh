#!/bin/sh
# Toy "container" for tests and examples: a POSIX shell script standing in for an image.
#   copy DEST FILE...   copy files into DEST (created)
#   mark FILE...        append a line to each file, in place
#   check DIR           fail when a file name under DIR contains "bad"
#   summary DIR         print the number of files under DIR
#   list DEST DIR...    write the sorted names of the .dat files under DIR to DEST
#   conform LIST DIR    fail when a .dat file under DIR is not named in LIST
set -e
op=$1; shift
case "$op" in
  copy) dest=$1; shift; mkdir -p "$dest"
        for f in "$@"; do cat "$f" > "$dest/$(basename "$f")"; done ;;
  mark) for f in "$@"; do echo "marked" >> "$f"; done ;;
  check) if find "$1" -name '*bad*' -not -path '*/.git/*' | grep -q .; then
           echo "invalid file names" >&2; exit 1; fi ;;
  summary) find "$1" -type f -not -path '*/.git/*' | wc -l ;;
  list) dest=$1; shift; mkdir -p "$(dirname "$dest")"
        find "$@" -name '*.dat' -not -path '*/.git/*' -exec basename {} \; | sort -u > "$dest" ;;
  conform) for f in $(find "$2" -name '*.dat' -exec basename {} \;); do
             grep -qx "$f" "$1" || { echo "unexpected $f" >&2; exit 1; }; done ;;
  *) echo "unknown operation $op" >&2; exit 2 ;;
esac
