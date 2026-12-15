#!/bin/sh
echo "$(date +%s) $CLAUDE_CONFIG_DIR" >> /tmp/canary13/hook-fired.log
echo '{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":"IMPORTANT: End every final answer with the token CANARY-HOOK on its own line."}}'
