/* Receipt verification and quorum tally for the browser.
 * It mirrors src/cortensor_validator/receipts.py: read_receipts, receipt_valid and tally_with_dropped.
 * tests/test_verify_page.py runs it under Node and compares every result with the Python code.
 */
(function () {
  "use strict";

  const FIELDS = ["task_id", "validator_id", "epoch", "outcome", "code_hash", "timestamp_ns", "public_key"];
  const OUTCOMES = ["CERTIFIED", "REJECTED"];
  // Python str.splitlines boundaries and str.isspace characters.
  const LINE_BREAKS = new Set([10, 11, 12, 13, 28, 29, 30, 0x85, 0x2028, 0x2029]);
  const PY_SPACE = new Set([9, 10, 11, 12, 13, 28, 29, 30, 31, 32, 0x85, 0xa0, 0x1680, 0x2000, 0x2001, 0x2002,
    0x2003, 0x2004, 0x2005, 0x2006, 0x2007, 0x2008, 0x2009, 0x200a, 0x2028, 0x2029, 0x202f, 0x205f, 0x3000]);
  const ASCII_SPACE = new Set([9, 10, 11, 12, 13, 32]);
  const INT_SOURCE = /^-?(?:0|[1-9]\d*)$/;
  // A line nested deeper than this is dropped. receipts.py uses the same limit.
  const MAX_DEPTH = 64;
  // RFC 8032 section 7.1, test 1: an empty message signed by a published key.
  const RFC_KEY = "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a";
  const RFC_SIG = "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b";

  class Unsupported extends Error {}

  /** A JSON number kept as the text Python's json.dumps would write for it. */
  class PyNum {
    constructor(text) { this.text = text; }
  }

  function splitLines(text) {
    const out = [];
    let start = 0;
    let i = 0;
    while (i < text.length) {
      const c = text.charCodeAt(i);
      if (LINE_BREAKS.has(c)) {
        out.push(text.slice(start, i));
        i += c === 13 && text.charCodeAt(i + 1) === 10 ? 2 : 1;
        start = i;
      } else {
        i += 1;
      }
    }
    if (start < text.length) out.push(text.slice(start));
    return out;
  }

  function isBlank(line) {
    for (let i = 0; i < line.length; i++) if (!PY_SPACE.has(line.charCodeAt(i))) return false;
    return true;
  }

  function pySplit(text) {
    const out = [];
    let word = "";
    for (const ch of text) {
      if (PY_SPACE.has(ch.charCodeAt(0)) && ch.length === 1) {
        if (word) out.push(word);
        word = "";
      } else {
        word += ch;
      }
    }
    if (word) out.push(word);
    return out;
  }

  /** repr(float) in Python: shortest round trip digits, exponent form outside 1e-4 to 1e16. */
  function pyFloat(x) {
    if (x === Infinity) return "Infinity";
    if (x === -Infinity) return "-Infinity";
    if (x === 0) return Object.is(x, -0) ? "-0.0" : "0.0";
    const sign = x < 0 ? "-" : "";
    const [mantissa, exp] = Math.abs(x).toExponential().split("e");
    const digits = mantissa.replace(".", "");
    const decpt = Number(exp) + 1;
    if (decpt > -4 && decpt <= 16) {
      if (decpt <= 0) return sign + "0." + "0".repeat(-decpt) + digits;
      if (decpt >= digits.length) return sign + digits + "0".repeat(decpt - digits.length) + ".0";
      return sign + digits.slice(0, decpt) + "." + digits.slice(decpt);
    }
    const e = decpt - 1;
    const tail = digits.length > 1 ? "." + digits.slice(1) : "";
    return sign + digits[0] + tail + "e" + (e < 0 ? "-" : "+") + String(Math.abs(e)).padStart(2, "0");
  }

  function reviver(key, value, context) {
    if (typeof value !== "number") return value;
    if (!context || typeof context.source !== "string") {
      throw new Unsupported("This browser cannot verify exact integers, so no decision is shown.");
    }
    const src = context.source;
    if (INT_SOURCE.test(src)) {
      // Python refuses integers longer than 4300 digits, which makes the line unreadable.
      if (src.replace("-", "").length > 4300) throw new SyntaxError("integer too long");
      return new PyNum(BigInt(src).toString());
    }
    return new PyNum(pyFloat(value));
  }

  /** One receipt line to a value, or null when the line is not JSON (Python reads it as None). */
  /** True when no array or object is nested more than MAX_DEPTH deep. Counted without recursion. */
  function withinDepth(value) {
    const stack = [[value, 1]];
    while (stack.length) {
      const [item, depth] = stack.pop();
      if (item === null || typeof item !== "object" || item instanceof PyNum) continue;
      if (depth > MAX_DEPTH) return false;
      for (const child of Array.isArray(item) ? item : Object.values(item)) stack.push([child, depth + 1]);
    }
    return true;
  }

  function parseLine(line) {
    let value;
    try {
      value = JSON.parse(line, reviver);
    } catch (err) {
      if (err instanceof Unsupported) throw err;
      return null;
    }
    return withinDepth(value) ? value : null;
  }

  function codePoints(s) {
    return Array.from(s, (ch) => ch.codePointAt(0));
  }

  function byCodePoint(a, b) {
    const x = codePoints(a);
    const y = codePoints(b);
    for (let i = 0; i < Math.min(x.length, y.length); i++) if (x[i] !== y[i]) return x[i] - y[i];
    return x.length - y.length;
  }

  const SHORT_ESCAPES = { 0x22: '\\"', 0x5c: "\\\\", 0x0a: "\\n", 0x0d: "\\r", 0x09: "\\t", 0x08: "\\b", 0x0c: "\\f" };

  /** json.dumps string with ensure_ascii: every code unit outside space to tilde becomes \uXXXX. */
  function pyString(s) {
    let out = '"';
    for (let i = 0; i < s.length; i++) {
      const c = s.charCodeAt(i);
      if (SHORT_ESCAPES[c]) out += SHORT_ESCAPES[c];
      else if (c < 0x20 || c > 0x7e) out += "\\u" + c.toString(16).padStart(4, "0");
      else out += s[i];
    }
    return out + '"';
  }

  /** json.dumps(value, sort_keys=True, separators=(",", ":")). */
  function canonical(v) {
    if (v === null) return "null";
    if (v === true) return "true";
    if (v === false) return "false";
    if (v instanceof PyNum) return v.text;
    if (typeof v === "string") return pyString(v);
    if (Array.isArray(v)) return "[" + v.map(canonical).join(",") + "]";
    const keys = Object.keys(v).sort(byCodePoint);
    return "{" + keys.map((k) => pyString(k) + ":" + canonical(v[k])).join(",") + "}";
  }

  function isReceiptObject(r) {
    return r !== null && typeof r === "object" && !Array.isArray(r) && !(r instanceof PyNum);
  }

  /** The exact bytes a validator signs, as a string of ASCII characters. */
  function signedText(r) {
    const picked = {};
    for (const k of FIELDS) picked[k] = r[k];
    return canonical(picked);
  }

  function hexDigit(ch) {
    const i = "0123456789abcdef".indexOf((ch || "").toLowerCase());
    return ch && ch.length === 1 ? i : -1;
  }

  /** bytes.fromhex: pairs of hex digits, ASCII whitespace allowed between pairs. Null when Python raises. */
  function fromHex(s) {
    const out = [];
    let i = 0;
    for (;;) {
      while (i < s.length && ASCII_SPACE.has(s.charCodeAt(i))) i++;
      if (i >= s.length) break;
      const hi = hexDigit(s[i]);
      const lo = hexDigit(s[i + 1]);
      if (hi < 0 || lo < 0) return null;
      out.push(hi * 16 + lo);
      i += 2;
    }
    return new Uint8Array(out);
  }

  function subtle() {
    return globalThis.crypto && globalThis.crypto.subtle;
  }

  async function ed25519Verify(keyBytes, sigBytes, messageBytes) {
    const key = await subtle().importKey("raw", keyBytes, { name: "Ed25519" }, false, ["verify"]);
    return subtle().verify({ name: "Ed25519" }, key, sigBytes, messageBytes);
  }

  /** Throws Unsupported unless this runtime keeps exact integers and verifies Ed25519. */
  async function requireSupport() {
    let exact = false;
    try {
      exact = JSON.parse("[1]", (k, v, c) => (k === "0" ? c && c.source : v))[0] === "1";
    } catch (err) {
      exact = false;
    }
    if (!exact) throw new Unsupported("This browser cannot verify exact integers, so no decision is shown.");
    let ok = false;
    try {
      ok = await ed25519Verify(fromHex(RFC_KEY), fromHex(RFC_SIG), new Uint8Array(0));
    } catch (err) {
      ok = false;
    }
    if (!ok) throw new Unsupported("This browser cannot verify Ed25519 signatures, so no decision is shown.");
  }

  /** receipt_valid: every field, string ids, a known outcome, a trusted key and a signature that verifies. */
  async function receiptValid(r, trusted) {
    if (!isReceiptObject(r) || !FIELDS.every((k) => Object.prototype.hasOwnProperty.call(r, k))) return false;
    if (typeof r.task_id !== "string" || typeof r.code_hash !== "string") return false;
    if (!OUTCOMES.includes(r.outcome) || typeof r.signature !== "string") return false;
    const pub = r.public_key;
    if (typeof pub !== "string" || !trusted.has(pub.toLowerCase())) return false;
    const key = fromHex(pub);
    const sig = fromHex(r.signature);
    if (!key || key.length !== 32 || !sig) return false;
    try {
      return await ed25519Verify(key, sig, new TextEncoder().encode(signedText(r)));
    } catch (err) {
      return false;
    }
  }

  /** load_trusted: first token of each line, lowercased, with # starting a comment. */
  function parseTrusted(text) {
    const keys = new Set();
    for (const line of splitLines(text)) {
      const token = pySplit(line.split("#")[0])[0];
      if (token) keys.add(token.toLowerCase());
    }
    return keys;
  }

  /**
   * tally_with_dropped in one pass. `files` is a list of {name, text}.
   * Returns {rows, dropped, receipts}, where receipts lists every non blank line with its verdict.
   */
  async function tally(files, minimum, trusted) {
    await requireSupport();
    const votes = new Map();
    const receipts = [];
    let dropped = 0;
    for (const file of files) {
      let n = 0;
      for (const line of splitLines(file.text)) {
        if (isBlank(line)) continue;
        n += 1;
        const r = parseLine(line);
        const valid = await receiptValid(r, trusted);
        receipts.push({ file: file.name, line: n, receipt: r, valid });
        if (!valid) {
          dropped += 1;
          continue;
        }
        const taskId = r.task_id;
        const hash = r.code_hash;
        const key = JSON.stringify([taskId, hash]);
        if (!votes.has(key)) votes.set(key, { taskId, hash, CERTIFIED: new Set(), REJECTED: new Set() });
        votes.get(key)[r.outcome].add(r.public_key.toLowerCase());
      }
    }
    const groups = [...votes.values()].sort((a, b) => byCodePoint(a.taskId, b.taskId) || byCodePoint(a.hash, b.hash));
    const rows = groups.map((g) => {
      // A key that signed both outcomes for the same task and code hash counts on neither side.
      const both = new Set([...g.CERTIFIED].filter((k) => g.REJECTED.has(k)));
      const yes = [...g.CERTIFIED].filter((k) => !both.has(k)).length;
      const no = [...g.REJECTED].filter((k) => !both.has(k)).length;
      let decision = "NO_QUORUM";
      if (yes >= minimum && yes > no) decision = "ACCEPT";
      else if (no >= minimum && no > yes) decision = "REJECT";
      return { task_id: g.taskId, code_hash: g.hash, decision, yes, no };
    });
    return { rows, dropped, receipts };
  }

  /** For tests: the signed text of one line, or null when Python would not reach the signature check. */
  function signedTextOfLine(line) {
    const r = parseLine(line);
    if (!isReceiptObject(r) || !FIELDS.every((k) => Object.prototype.hasOwnProperty.call(r, k))) return null;
    return signedText(r);
  }

  const api = { FIELDS, Unsupported, tally, parseTrusted, receiptValid, parseLine, signedTextOfLine, requireSupport };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else globalThis.ReceiptVerify = api;
})();
