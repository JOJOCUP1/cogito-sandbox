#!/bin/sh
# First start: copy the seed agent into the persistent volume.
# After that, the agent's own (self-modified) copy is used.
[ -f /agent/cogito.py ] || cp /seed/cogito.py /agent/cogito.py
exec python /agent/cogito.py --db /agent/cogito_memory.sqlite "$@"
