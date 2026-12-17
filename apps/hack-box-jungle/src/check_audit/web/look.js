/* What a project is made of, from the names of its files. The same rules as catalog.py. */
import { LANGUAGES } from "/languages.js";

const count = (files, names) => {
  const found = {};
  for (const file of files) {
    const name = names[(/\.[^./]+$/.exec(file)?.[0] ?? "").toLowerCase()];
    if (name) found[name] = (found[name] ?? 0) + 1;
  }
  return Object.fromEntries(Object.entries(found).sort((a, b) => b[1] - a[1]));
};
export function lookAt(files, packs) {
  const live = files.some((file) => /\.py$|(^|\/)package\.json$/.test(file));
  const useful = {};
  for (const pack of packs) for (const goal of pack.goals) {
    const rule = goal.needs ? new RegExp(goal.needs) : null;
    useful[goal.id] = (pack.id === "runs" || pack.id === "outside" ? live : !rule || files.some((file) => rule.test(file))) ? "yes" : "no";
  }
  return { languages: count(files, { ...LANGUAGES.unread, ...LANGUAGES.names }), unread: count(files, LANGUAGES.unread), useful };
}
/* GitHub allows each visitor some of these a minute, with no account. */
export async function namesOf(project) {
  const reply = await fetch(`https://api.github.com/repos/${project}/git/trees/HEAD?recursive=1`).catch(() => null);
  if (reply?.status === 404) return "missing";
  if (reply?.status === 409) return "empty";
  if (!reply?.ok) return null;
  return (await reply.json()).tree.filter((row) => row.type === "blob").map((row) => row.path);
}
