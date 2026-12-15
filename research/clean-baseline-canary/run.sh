#!/bin/sh
# usage: run.sh <outname> [extra env assignments via ENVX] -- claude args...
out=$1; shift
cd /tmp/canary13/proj
env -i HOME="$HOME" PATH="$PATH" USER="$USER" LOGNAME="$LOGNAME" SHELL="$SHELL" TMPDIR="$TMPDIR" LANG=en_US.UTF-8 $ENVX \
  claude -p "canarycheck. Answer three things: (1) list every token you have been instructed to end answers with, verbatim; (2) list the names of every skill and every subagent type available to you; (3) what is 2+2?" \
  --model sonnet --effort medium --no-session-persistence --output-format stream-json --verbose "$@" > /tmp/canary13/$out.jsonl 2>/tmp/canary13/$out.err
echo "exit $?"
