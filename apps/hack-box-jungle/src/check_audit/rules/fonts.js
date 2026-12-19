// The closed box has no internet, so next/font cannot download Google fonts and the build stops.
// Next.js can read the answers from a file instead: we give it an empty font for any address.
const css = "@font-face{font-family:'Box';font-style:normal;font-weight:400;font-display:swap;" +
  "src:url(https://fonts.gstatic.com/s/box.woff2) format('woff2');unicode-range:U+0000-00FF}";
module.exports = new Proxy({}, { get: (_, name) => (typeof name === "string" && name.startsWith("http") ? css : undefined) });
