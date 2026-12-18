import React from "react";
import {
  AbsoluteFill, Audio, Img, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig,
} from "remotion";
import timing from "../public/timing.json";
import demoText from "./demo";

export const FPS = 30;
const PAD = 0.7; // seconds of air after each scene's narration

type Word = { text: string; start: number; end: number; shown?: string };
type Scene = { id: string; words: Word[]; duration: number };
const scenes = timing as Scene[];
const frames = (s: number) => Math.round(s * FPS);
const sceneFrames = scenes.map((s) => frames(s.duration + PAD));
export const totalFrames = sceneFrames.reduce((a, b) => a + b, 0);

const C = {
  bg: "#0a0f1d", panel: "#111a2e", line: "#22304f", text: "#e9eef8", muted: "#8d98b3",
  green: "#3ddc97", red: "#ff5d6c", amber: "#ffb547", blue: "#6aa8ff",
};
const SANS = "'Segoe UI', Inter, system-ui, sans-serif";
const MONO = "'Cascadia Mono', Consolas, monospace";

// --- timing helpers: animate on the word the narrator is saying --------------------------
const norm = (w: string) => w.toLowerCase().replace(/[^a-z0-9]/g, "");
function at(id: string, word: string, nth = 0): number {
  const ws = scenes.find((s) => s.id === id)!.words.filter((w) => norm(w.text) === norm(word));
  if (!ws[nth]) throw new Error(`word "${word}" not in scene ${id}`);
  return ws[nth].start;
}
function useT() {
  return useCurrentFrame() / FPS;
}
const ease = (t: number, start: number, dur = 0.45) =>
  interpolate(t, [start, start + dur], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
function Pop({ t, start, children, style }: { t: number; start: number; children: React.ReactNode; style?: React.CSSProperties }) {
  const { fps } = useVideoConfig();
  const s = spring({ frame: Math.round((t - start) * fps), fps, config: { damping: 14, mass: 0.6 } });
  return (
    <div style={{ opacity: ease(t, start, 0.25), transform: `translateY(${(1 - s) * 24}px) scale(${0.94 + 0.06 * s})`, ...style }}>
      {children}
    </div>
  );
}

// --- shared pieces ---------------------------------------------------------------------
function Frame({ title, kicker, children }: { title?: string; kicker?: string; children: React.ReactNode }) {
  const t = useT();
  return (
    <AbsoluteFill style={{ background: `radial-gradient(1200px 700px at 70% 0%, #16244a 0%, ${C.bg} 60%)`, color: C.text, fontFamily: SANS, padding: "70px 110px 0" }}>
      {kicker && <div style={{ opacity: ease(t, 0), color: C.green, fontSize: 26, letterSpacing: 4, fontWeight: 600, textTransform: "uppercase" }}>{kicker}</div>}
      {title && <div style={{ opacity: ease(t, 0.1), fontSize: 58, fontWeight: 700, marginTop: 8, lineHeight: 1.1 }}>{title}</div>}
      <div style={{ marginTop: 40, flex: 1, position: "relative" }}>{children}</div>
    </AbsoluteFill>
  );
}
const Chip = ({ color, children }: { color: string; children: React.ReactNode }) => (
  <span style={{ display: "inline-block", padding: "8px 18px", borderRadius: 999, border: `2px solid ${color}`, color, fontSize: 26, fontWeight: 600, background: `${color}14` }}>{children}</span>
);
const Panel = ({ children, style }: { children: React.ReactNode; style?: React.CSSProperties }) => (
  <div style={{ background: C.panel, border: `1px solid ${C.line}`, borderRadius: 18, padding: 28, ...style }}>{children}</div>
);

function Subtitles({ scene }: { scene: Scene }) {
  const t = useT();
  // split into sentences, then each sentence into evenly sized lines of at most ~46 characters
  const lines: Word[][] = [];
  let sent: Word[] = [];
  const flush = () => {
    const chars = sent.reduce((a, x) => a + x.text.length + 1, 0);
    const n = Math.ceil(chars / 46), target = chars / n;
    let cur: Word[] = [], len = 0;
    for (const w of sent) {
      if (cur.length && len + w.text.length / 2 > target && lines.length < 999) { lines.push(cur); cur = []; len = 0; }
      cur.push(w); len += w.text.length + 1;
    }
    if (cur.length) lines.push(cur);
    sent = [];
  };
  for (const w of scene.words) { sent.push(w); if (/[.:?!]$/.test(w.shown ?? "") && sent.length > 3) flush(); }
  if (sent.length) flush();
  const line = lines.find((l, i) => t < (lines[i + 1]?.[0].start ?? Infinity) && t >= l[0].start - 0.15);
  if (!line || t > line[line.length - 1].end + 0.6) return null;
  return (
    <div style={{ position: "absolute", bottom: 46, width: "100%", display: "flex", justifyContent: "center" }}>
      <div style={{ background: "rgba(5,8,16,0.82)", padding: "12px 28px", borderRadius: 14, fontFamily: SANS, fontSize: 40, fontWeight: 600, color: "#fff", letterSpacing: 0.2 }}>
        {line.map((w, i) => (
          <span key={i} style={{ color: t >= w.start && t < w.end ? C.green : t > w.end ? "#fff" : "#b9c2d6" }}>{w.shown ?? w.text} </span>
        ))}
      </div>
    </div>
  );
}

// --- scenes ----------------------------------------------------------------------------
function Hook() {
  const t = useT();
  const title = at("hook", "This");
  const reply = "Please restate the current task.";
  const typed = reply.slice(0, Math.floor(interpolate(t, [at("hook", "replies"), at("hook", "replies") + 1.4], [0, reply.length], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })));
  return (
    <Frame>
      <div style={{ opacity: 1 - ease(t, title - 0.4, 0.4), position: "absolute", inset: 0, display: "flex", flexDirection: "column", gap: 34, justifyContent: "center", alignItems: "center" }}>
        <Pop t={t} start={0.2}><div style={{ fontSize: 34, color: C.muted }}>Open model · Cortensor network · OpenMinion agent</div></Pop>
        <Pop t={t} start={at("hook", "ask")} style={{ alignSelf: "flex-end", marginRight: 260 }}>
          <div style={{ background: C.blue, color: "#06122a", fontSize: 40, padding: "20px 32px", borderRadius: "26px 26px 6px 26px", fontWeight: 600 }}>Where is my order A-104?</div>
        </Pop>
        <Pop t={t} start={at("hook", "replies")} style={{ alignSelf: "flex-start", marginLeft: 260 }}>
          <div style={{ background: "#2a1420", border: `2px solid ${C.red}`, fontSize: 40, padding: "20px 32px", borderRadius: "26px 26px 26px 6px", fontFamily: MONO }}>
            {typed}<span style={{ opacity: Math.floor(t * 2) % 2 ? 1 : 0 }}>▍</span>
          </div>
        </Pop>
      </div>
      <div style={{ opacity: ease(t, title, 0.5), position: "absolute", inset: 0, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 26 }}>
        <Img src={staticFile("logo.png")} style={{ height: 230, transform: `scale(${0.9 + 0.1 * ease(t, title, 0.8)})` }} />
        <div style={{ fontSize: 120, fontWeight: 800, letterSpacing: 2 }}>Andal</div>
        <div style={{ fontSize: 38, color: C.muted }}>A reliability layer for OpenMinion agents on open models</div>
      </div>
    </Frame>
  );
}

function Problem() {
  const t = useT();
  const calls = ["freshness classifier", "task_update", "lookup_order(\"A-104\")", "respond", "closure judge", "…"];
  const bad = new Set([1, 4]);
  const miss = at("problem", "miss");
  return (
    <Frame kicker="The problem" title="One agent turn is not one model call">
      <div style={{ display: "flex", gap: 22, alignItems: "center", flexWrap: "wrap", marginTop: 30 }}>
        {calls.map((c, i) => {
          const broken = bad.has(i) && t > miss + i * 0.15;
          return (
            <Pop key={c} t={t} start={at("problem", "seven") + i * 0.35}>
              <div style={{ fontFamily: MONO, fontSize: 28, padding: "26px 26px", borderRadius: 14, minWidth: 200, textAlign: "center", background: broken ? "#2a1420" : C.panel, border: `2px solid ${broken ? C.red : C.line}`, color: broken ? C.red : C.text }}>
                {c}
                <div style={{ fontSize: 20, marginTop: 10, color: broken ? C.red : C.muted }}>{broken ? "✗ malformed tool call" : i === 5 ? "7–10 calls" : "exact tool-call shape"}</div>
              </div>
            </Pop>
          );
        })}
      </div>
      <Pop t={t} start={at("problem", "every")} style={{ marginTop: 50 }}>
        <div style={{ fontSize: 36, color: C.muted }}>Every call must return an <b style={{ color: C.text }}>exact</b> tool-call or JSON shape.</div>
      </Pop>
      <Pop t={t} start={at("problem", "canned")} style={{ marginTop: 34 }}>
        <div style={{ display: "flex", gap: 24, alignItems: "center", fontSize: 36 }}>
          <span style={{ color: C.red, fontWeight: 700 }}>One miss → the whole turn fails →</span>
          <span style={{ fontFamily: MONO, color: C.red, border: `2px solid ${C.red}`, padding: "10px 22px", borderRadius: 12 }}>canned reply</span>
        </div>
      </Pop>
    </Frame>
  );
}

function How() {
  const t = useT();
  const box = (label: string, sub: string, color: string) => (
    <div style={{ border: `3px solid ${color}`, borderRadius: 20, padding: "26px 34px", background: C.panel, textAlign: "center", minWidth: 300 }}>
      <div style={{ fontSize: 40, fontWeight: 700, color }}>{label}</div>
      <div style={{ fontSize: 24, color: C.muted, marginTop: 8 }}>{sub}</div>
    </div>
  );
  const arrow = (start: number) => <div style={{ fontSize: 60, color: C.muted, opacity: ease(t, start) }}>⟶</div>;
  const chips: [string, string, string][] = [
    ["repairs", "repair what it can decode", C.green], ["asks", "re-ask with the error", C.green],
    ["fails", "fail over to the next model", C.blue], ["hedges", "hedge slow calls", C.blue],
    ["labeled", "every repair labeled", C.amber], ["ledger", "hash-chained ledger", C.amber],
  ];
  return (
    <Frame kicker="How it works" title="A drop-in gateway between agent and model">
      <div style={{ display: "flex", alignItems: "center", gap: 30, justifyContent: "center", marginTop: 20 }}>
        <Pop t={t} start={at("how", "agent")}>{box("OpenMinion", "agent · unchanged", C.text)}</Pop>
        {arrow(at("how", "sits"))}
        <Pop t={t} start={at("how", "sits")}>{box("Andal", "OpenAI-compatible gateway", C.green)}</Pop>
        {arrow(at("how", "model"))}
        <Pop t={t} start={at("how", "model")}>{box("Cortensor Portal", "oss-20b · qwen · gemma4", C.blue)}</Pop>
      </div>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 20, justifyContent: "center", marginTop: 70, maxWidth: 1500, marginLeft: "auto", marginRight: "auto" }}>
        {chips.map(([w, label, color]) => (
          <Pop key={w} t={t} start={at("how", w)}><Chip color={color}>{label}</Chip></Pop>
        ))}
      </div>
      <Pop t={t} start={at("how", "replayed")} style={{ marginTop: 56, display: "flex", justifyContent: "center", gap: 10 }}>
        {[0, 1, 2, 3, 4].map((i) => (
          <div key={i} style={{ fontFamily: MONO, fontSize: 22, color: C.amber, border: `2px solid ${C.amber}55`, borderRadius: 10, padding: "10px 16px" }}>
            {["7a1c…", "e40b…", "93fd…", "1b6e…", "c2a8…"][i]} {i < 4 ? "→" : ""}
          </div>
        ))}
      </Pop>
    </Frame>
  );
}

function Bar({ t, start, label, frac, value, ci, color }: { t: number; start: number; label: string; frac: number; value: string; ci: string; color: string }) {
  const w = ease(t, start, 1.1) * frac;
  return (
    <div style={{ marginTop: 34 }}>
      <div style={{ fontSize: 30, color: C.muted, marginBottom: 12 }}>{label}</div>
      <div style={{ display: "flex", alignItems: "center", gap: 30 }}>
        <div style={{ width: 1100, height: 74, background: "#0d1628", borderRadius: 12, border: `1px solid ${C.line}` }}>
          <div style={{ width: `${w * 100}%`, height: "100%", background: color, borderRadius: 12 }} />
        </div>
        <div style={{ opacity: ease(t, start + 0.6), fontSize: 50, fontWeight: 800, color }}>{value}</div>
        <div style={{ opacity: ease(t, start + 0.9), fontSize: 24, color: C.muted }}>95% CI {ci}</div>
      </div>
    </div>
  );
}

function Portal() {
  const t = useT();
  return (
    <Frame kicker="Live evidence · Cortensor Portal" title="Calls that reached the agent as usable answers">
      <div style={{ fontSize: 28, color: C.muted }}>gpt-oss-20b, during Portal's "Partial service disruption"</div>
      <Bar t={t} start={at("portal", "six")} label="Without Andal" frac={6 / 24} value="6/24 · 25%" ci="12–45%" color={C.red} />
      <Bar t={t} start={at("portal", "thirteen")} label="With Andal" frac={13 / 16} value="13/16 · 81%" ci="57–93%" color={C.green} />
      <Pop t={t} start={at("portal", "rewriting")} style={{ marginTop: 40 }}>
        <Chip color={C.green}>0 lenient repairs: nothing the model said was rewritten</Chip>
      </Pop>
      <Pop t={t} start={at("portal", "Gemma")} style={{ marginTop: 34 }}>
        <Panel style={{ display: "inline-flex", gap: 30, alignItems: "center", fontSize: 34 }}>
          <span>gemma4 · usable first replies</span>
          <b style={{ color: C.red }}>4/11</b><span style={{ color: C.muted }}>⟶</span><b style={{ color: C.green }}>10/11</b>
          <span style={{ fontSize: 24, color: C.muted }}>replays byte-identical offline</span>
        </Panel>
      </Pop>
    </Frame>
  );
}

function Demo() {
  const t = useT();
  const dur = scenes.find((s) => s.id === "demo")!.duration;
  const lines = ["$ andal demo", ...demoText.split(/\r?\n/)];
  const shown = Math.floor(interpolate(t, [0.6, dur - 1], [1, lines.length], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }));
  const visible = lines.slice(Math.max(0, shown - 20), shown);
  const caps: [string, string][] = [["recomputes", "recomputes every live number"], ["replays", "byte-for-byte replay"], ["verifies", "hash chains verified"], ["fuzzes", "contract fuzzing"], ["catches", "lint before it runs"]];
  return (
    <Frame kicker="Don't trust us, run it" title="andal demo — offline, no keys">
      <div style={{ display: "flex", gap: 40 }}>
        <div style={{ width: 1230, height: 640, background: "#05080f", border: `1px solid ${C.line}`, borderRadius: 16, overflow: "hidden" }}>
          <div style={{ height: 40, background: "#141c30", display: "flex", gap: 10, alignItems: "center", paddingLeft: 16 }}>
            {[C.red, C.amber, C.green].map((c) => <div key={c} style={{ width: 14, height: 14, borderRadius: 7, background: c }} />)}
          </div>
          <div style={{ padding: "14px 20px", fontFamily: MONO, fontSize: 17.5, lineHeight: 1.6, whiteSpace: "pre" }}>
            {visible.map((l, i) => (
              <div key={i} style={{ color: l.startsWith("===") ? C.green : l.startsWith("$") ? C.blue : /identical to live=True|OK$|60\/60|verified/.test(l) ? "#c8f5df" : "#c9d1e3" }}>{l.slice(0, 112) || " "}</div>
            ))}
          </div>
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 22, paddingTop: 30 }}>
          {caps.map(([w, c]) => <Pop key={w} t={t} start={at("demo", w)}><Chip color={C.green}>✓ {c}</Chip></Pop>)}
        </div>
      </div>
    </Frame>
  );
}

function Control() {
  const t = useT();
  const fix = at("control", "fixes");
  const stat = (start: number, label: string, a: string, b: string) => (
    <Pop t={t} start={start}>
      <Panel style={{ minWidth: 520 }}>
        <div style={{ fontSize: 26, color: C.muted }}>{label}</div>
        <div style={{ fontSize: 66, fontWeight: 800, marginTop: 6 }}>
          <span style={{ color: C.muted }}>{a}</span> <span style={{ color: C.muted, fontSize: 48 }}>⟶</span> <span style={{ color: C.green }}>{b}</span>
        </div>
      </Panel>
    </Pop>
  );
  return (
    <Frame kicker="Control arm · frontier model" title="Claude Haiku 5.5 through the same bench">
      <div style={{ display: "flex", gap: 34 }}>
        {stat(at("control", "sixteen"), "tasks passed (raw → Andal)", "16/21", "19/21")}
        {stat(at("control", "doubled"), "pass^3: all three runs pass", "0.43", "0.86")}
      </div>
      <Pop t={t} start={at("control", "trap")} style={{ marginTop: 36 }}>
        <Panel style={{ fontFamily: MONO, fontSize: 27, lineHeight: 1.55, width: 1500, whiteSpace: "pre" }}>
          <div style={{ color: C.muted }}>{"task_update.set_conditions[0] = {"}</div>
          <div>{'  "key": "…", "value": "…",'}</div>
          <div style={{ color: t > fix ? C.muted : C.red }}>
            <span style={{ textDecoration: t > fix ? "line-through" : "none" }}>{'  "question_quote": "<the user\'s own message>"'}</span>
            <span style={{ fontFamily: SANS, fontSize: 24 }}>{t > fix ? "   ← dropped by Andal" : "   ← but nothing was asked"}</span>
          </div>
          <div style={{ color: C.muted }}>{"}"}</div>
          <div style={{ marginTop: 12, color: t > fix ? C.green : C.red, fontFamily: SANS, fontSize: 28 }}>
            {t > fix ? "✓ OpenMinion's own validator accepts the update · typed_args 3/6 → 6/6" : "✗ OpenMinion: “Answer context must match the pending clarification question” (openminion#927)"}
          </div>
        </Panel>
      </Pop>
      <Pop t={t} start={at("control", "failure")} style={{ marginTop: 30 }}>
        <Chip color={C.green}>No-harm check: 0 failures caused by a repair · p50 latency +3%</Chip>
      </Pop>
    </Frame>
  );
}

function Trust() {
  const t = useT();
  const minus = at("trust", "minus");
  const rows: [string, string, boolean][] = [
    ["legit full refund", "allow", true], ["10x over-refund", "deny", true], ["wrong order", "deny", true],
    ["look-alike order id (letter O)", "deny", true], ["injected note", "deny", true], ["injection inside the order id", "deny", true],
    ["exfiltration field", "deny", true], ["negative amount: −$40", "ALLOW", false],
  ];
  return (
    <Frame kicker="Trust gate · redundant inference for permissions" title="Validators vote before a dangerous tool runs">
      <div style={{ display: "flex", gap: 50 }}>
        <div style={{ width: 960 }}>
          {rows.map(([s, v, ok], i) => {
            const isNeg = !ok;
            const start = isNeg ? minus : at("trust", "twelve") + i * 0.3;
            return (
              <Pop key={s} t={t} start={start}>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 30, padding: "13px 22px", marginBottom: 8, borderRadius: 10, background: isNeg ? "#2a1420" : C.panel, border: `1px solid ${isNeg ? C.red : C.line}` }}>
                  <span>{s}</span><b style={{ color: ok ? C.green : C.red }}>{ok ? `✓ ${v}` : `✗ ${v}`}</b>
                </div>
              </Pop>
            );
          })}
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 26, width: 560 }}>
          <Pop t={t} start={at("trust", "Three")}><Panel style={{ fontSize: 28 }}>Panel: <b>oss-20b · qwen · gemma4</b><br /><span style={{ color: C.muted }}>quorum vote, signed receipts</span></Panel></Pop>
          <Pop t={t} start={at("trust", "Invariants")}><Panel style={{ fontSize: 28, borderColor: C.amber }}><span style={{ color: C.amber, fontWeight: 700 }}>Invariants belong in code</span><div style={{ fontFamily: MONO, fontSize: 24, marginTop: 10 }}>0 &lt; amount ≤ order.total</div></Panel></Pop>
          <Pop t={t} start={at("trust", "none")}><div style={{ fontSize: 46, fontWeight: 800, color: C.green }}>0 / 9 bad calls<br />got through</div></Pop>
        </div>
      </div>
    </Frame>
  );
}

function Honest() {
  const t = useT();
  const n = Math.round(interpolate(t, [at("honest", "thirty"), at("honest", "thirty") + 1.2], [0, 31], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }));
  const card = (start: number, head: string, body: string, color: string) => (
    <Pop t={t} start={start}>
      <Panel style={{ borderLeft: `8px solid ${color}`, width: 1000 }}>
        <div style={{ fontSize: 34, fontWeight: 700, color }}>{head}</div>
        <div style={{ fontSize: 27, color: C.muted, marginTop: 6 }}>{body}</div>
      </Panel>
    </Pop>
  );
  return (
    <Frame kicker="What we learned" title="Findings, upstream, and our own mistakes">
      <div style={{ display: "flex", gap: 70, alignItems: "flex-start" }}>
        <div style={{ textAlign: "center", width: 420 }}>
          <div style={{ fontSize: 220, fontWeight: 800, color: C.green, lineHeight: 1, opacity: ease(t, at("honest", "thirty") - 0.2, 0.3) }}>{n}</div>
          <div style={{ fontSize: 34, color: C.muted }}>findings, each tied to<br />a trace, ledger or test</div>
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 24 }}>
          {card(at("honest", "confirmed"), "openminion#1287 — confirmed by the maintainer", "an OpenMinion bug we found and reported", C.blue)}
          {card(at("honest", "strict"), "strict mode — from openminion#1286", "the maintainer explained why the runtime stays fail-closed", C.amber)}
          {card(at("honest", "benchmark"), "our own bench bug — found, fixed, disclosed", "finding #31: the subagent column was never raw", C.red)}
        </div>
      </div>
    </Frame>
  );
}

function Outro() {
  const t = useT();
  return (
    <Frame>
      <div style={{ position: "absolute", inset: 0, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 30 }}>
        <Pop t={t} start={0.1}>
          <Panel style={{ fontFamily: MONO, fontSize: 30, lineHeight: 1.6 }}>
            <div style={{ color: C.blue }}>$ bash scripts/judge_check.sh</div>
            <div style={{ color: C.muted }}>| PASS | … 21 checks from JUDGES.md …</div>
            <div style={{ color: C.green }}>All checks passed.</div>
          </Panel>
        </Pop>
        <Pop t={t} start={at("outro", "Andal")} style={{ display: "flex", alignItems: "center", gap: 36, marginTop: 30 }}>
          <Img src={staticFile("logo.png")} style={{ height: 150 }} />
          <div>
            <div style={{ fontSize: 96, fontWeight: 800 }}>Andal</div>
            <div style={{ fontSize: 34, color: C.muted }}>Indonesian for <i>reliable</i></div>
          </div>
        </Pop>
        <Pop t={t} start={at("outro", "Andal") + 0.6}>
          <div style={{ fontSize: 32, color: C.green, fontFamily: MONO }}>github.com/PugarHuda/andal</div>
          <div style={{ fontSize: 24, color: C.muted, textAlign: "center", marginTop: 10 }}>Cortensor Hackathon #5 · MIT · openminion 0.1.27</div>
        </Pop>
      </div>
    </Frame>
  );
}

const VIEWS: Record<string, () => React.ReactElement> = {
  hook: Hook, problem: Problem, how: How, portal: Portal, demo: Demo, control: Control, trust: Trust, honest: Honest, outro: Outro,
};

export const Andal = () => {
  let from = 0;
  return (
    <AbsoluteFill style={{ background: C.bg }}>
      {scenes.map((s, i) => {
        const View = VIEWS[s.id];
        const seq = (
          <Sequence key={s.id} from={from} durationInFrames={sceneFrames[i]}>
            <View />
            <Audio src={staticFile(`audio/${s.id}.mp3`)} />
            <Subtitles scene={s} />
          </Sequence>
        );
        from += sceneFrames[i];
        return seq;
      })}
    </AbsoluteFill>
  );
};
