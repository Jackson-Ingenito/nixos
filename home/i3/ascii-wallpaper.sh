#!/usr/bin/env bash
TRAIL="#253857"
HEAD="#3a5480"  #These colors are fallbacks if the machine has no specified color
[ -f ~/.config/i3/wallpaper-colors ] && source ~/.config/i3/wallpaper-colors
COLS=300
ROWS=100

exec xwinwrap -b -s -fs -st -sp -nf -ov -- \
  xterm -into WID -geometry "${COLS}x${ROWS}" \
    -bg black \
    -xrm "XTerm*color2: $TRAIL" \  # character trail
    -xrm "XTerm*color10: $TRAIL" \ # bold character trail
    -xrm "XTerm*color7: $HEAD" \ #leading character
    -xrm "XTerm*color15: $HEAD" \ #leading character, bold
    -fa monospace -fs 10 \
    -e cmatrix -b -u 8
