#!/usr/bin/env bash
COLS=300
ROWS=100

exec xwinwrap -b -s -fs -st -sp -nf -ov -- \
  xterm -into WID -geometry "${COLS}x${ROWS}" \
    -bg black \
    -xrm 'XTerm*color2: #253857' \
    -xrm 'XTerm*color10: #253857' \
    -xrm 'XTerm*color7: #535d6e' \
    -xrm 'XTerm*color15: #535d6e' \
    -fa monospace -fs 10 \
    -e cmatrix -b -u 8
