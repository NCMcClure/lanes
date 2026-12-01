#!/bin/bash
# Re-render the README figures: ./render.sh (needs Node 22+, google-chrome, ffmpeg, and `npm install` in app/ for the fonts).
# Each figure is a pure function of its clock (front-door.js, pieces.js); capture.mjs holds that clock at 15 frames
# a second in headless Chrome, and ffmpeg builds a GIF with a palette taken from the figure's own frames.
set -e
cd "$(dirname "$0")"
FONTS=../../../app/node_modules/@fontsource
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp lib.js icons.js front-door.js pieces.js "$work/"
for fig in front-door:720:700:20100 pieces:720:780:16200; do
  IFS=: read -r name w h ms <<<"$fig"
  cat > "$work/$name.html" <<HTML
<!doctype html><html><head><meta charset="utf-8"><style>
@font-face{font-family:Manrope;font-weight:500;src:url($PWD/$FONTS/manrope/files/manrope-latin-500-normal.woff2)}
@font-face{font-family:Manrope;font-weight:600;src:url($PWD/$FONTS/manrope/files/manrope-latin-600-normal.woff2)}
@font-face{font-family:Manrope;font-weight:700;src:url($PWD/$FONTS/manrope/files/manrope-latin-700-normal.woff2)}
@font-face{font-family:Manrope;font-weight:800;src:url($PWD/$FONTS/manrope/files/manrope-latin-800-normal.woff2)}
@font-face{font-family:'DM Mono';font-weight:400;src:url($PWD/$FONTS/dm-mono/files/dm-mono-latin-400-normal.woff2)}
@font-face{font-family:'DM Mono';font-weight:500;src:url($PWD/$FONTS/dm-mono/files/dm-mono-latin-500-normal.woff2)}
html,body{margin:0;padding:0;overflow:hidden}svg{display:block}
</style></head><body><script src="lib.js"></script><script src="icons.js"></script><script src="$name.js"></script></body></html>
HTML
  for theme in light dark; do
    node capture.mjs "$work/$name.html" "$work/$name-$theme" "$theme" "$w" "$h" 1.5 "fps:15:$ms"
    ffmpeg -loglevel error -y -framerate 15 -i "$work/$name-$theme/f%04d.png" \
      -vf "split[a][b];[a]palettegen=max_colors=128:stats_mode=full[p];[b][p]paletteuse=dither=none" \
      -loop 0 "../$name.$theme.gif"
  done
done
ls -l ../*.gif
