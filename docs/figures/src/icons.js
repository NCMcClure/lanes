// lucide-style 24px glyphs (ISC), drawn as hairline paths
const ICON = {
  thumb: "M7 10v12M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z",
  link: "M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71",
  image: "M3 5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2ZM21 15l-5-5L5 21M9 9m-2 0a2 2 0 1 0 4 0a2 2 0 1 0-4 0",
  check: "M20 6 9 17l-5-5",
};
function icon(name, x, y, size, stroke, sw = 2) {
  const k = size / 24;
  return `<g transform="translate(${x},${y}) scale(${k})"><path d="${ICON[name]}" fill="none" stroke="${stroke}" stroke-width="${sw / k}" stroke-linecap="round" stroke-linejoin="round"/></g>`;
}
