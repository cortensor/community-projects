/* Entering with GitHub. The person types a short code there, so we need no fixed address and no client secret. */
import { lock, unlock } from "./vault.js";

const now = () => Date.now() / 1000;

async function oauth(path, fields) {
  const reply = await fetch(`https://github.com/login/${path}`, {
    method: "POST", headers: { Accept: "application/json", "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams(fields),
  });
  return reply.json().catch(() => ({ error: "github" }));
}
export function api(path, token) {
  return fetch(`https://api.github.com${path}`, {
    headers: { Accept: "application/vnd.github+json", "User-Agent": "hack-box-jungle", "X-GitHub-Api-Version": "2022-11-28", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
  });
}

export async function begin(env, owner, place) {
  // Each try leaves its own row, so a new code does not hide the ones before.
  const tried = await env.DB.prepare("INSERT INTO login_tries (place, at) SELECT ?1, ?2 WHERE (SELECT COUNT(*) FROM login_tries WHERE place = ?1 AND at > ?2 - 900) < 8").bind(place, now()).run();
  if (!tried.meta.changes) return null;
  const said = await oauth("device/code", { client_id: env.GITHUB_CLIENT_ID });
  if (!said.device_code) return null;
  await env.DB.prepare("INSERT OR REPLACE INTO logins (owner, code, until, place) VALUES (?, ?, ?, ?)")
    .bind(owner, await lock(env, said.device_code), now() + said.expires_in, place).run();
  return { code: said.user_code, address: "https://github.com/login/device", every: Math.max(5, said.interval ?? 5) };
}

/* "pending", "slow", "expired" or "in". */
export async function finish(env, owner) {
  const login = await env.DB.prepare("SELECT code, until FROM logins WHERE owner = ?").bind(owner).first();
  if (!login || login.until < now()) return "expired";
  const said = await oauth("oauth/access_token", {
    client_id: env.GITHUB_CLIENT_ID, device_code: await unlock(env, login.code), grant_type: "urn:ietf:params:oauth:grant-type:device_code",
  });
  if (said.error === "authorization_pending") return "pending";
  if (said.error === "slow_down") return "slow";
  await env.DB.prepare("DELETE FROM logins WHERE owner = ?").bind(owner).run();
  if (!said.access_token) return "expired";
  const person = await (await api("/user", said.access_token)).json();
  if (!person.id) return "expired";
  await env.DB.batch([
    env.DB.prepare(`INSERT INTO accounts (id, login, access, access_until, refresh, refresh_until) VALUES (?, ?, ?, ?, ?, ?)
      ON CONFLICT (id) DO UPDATE SET login = excluded.login, access = excluded.access, access_until = excluded.access_until, refresh = excluded.refresh, refresh_until = excluded.refresh_until`)
      .bind(person.id, person.login, ...(await sealed(env, said))),
    env.DB.prepare("INSERT OR REPLACE INTO sessions (owner, account, created) VALUES (?, ?, ?)").bind(owner, person.id, now()),
  ]);
  return "in";
}
async function sealed(env, said) {
  return [await lock(env, said.access_token), now() + (said.expires_in ?? 10 * 365 * 86400) /* no end date: the app does not use tokens that expire */, await lock(env, said.refresh_token ?? ""), now() + (said.refresh_token_expires_in ?? 0)];
}

/* A token that works for some minutes more, or null when the person has to enter again. */
export async function tokenOf(env, account) {
  const row = await env.DB.prepare("SELECT * FROM accounts WHERE id = ?").bind(account).first();
  if (!row) return null;
  if (row.access_until > now() + 900) return unlock(env, row.access);
  const refresh = row.refresh_until > now() ? await unlock(env, row.refresh) : "";
  if (!refresh) return null;
  const said = await oauth("oauth/access_token", { client_id: env.GITHUB_CLIENT_ID, grant_type: "refresh_token", refresh_token: refresh });
  if (!said.access_token) return null;
  await env.DB.prepare("UPDATE accounts SET access = ?, access_until = ?, refresh = ?, refresh_until = ? WHERE id = ?").bind(...(await sealed(env, said)), account).run();
  return said.access_token;
}

/* The repos that the person chose for this app, and nothing else. */
export async function repos(token) {
  const places = (await (await api("/user/installations?per_page=20", token)).json()).installations ?? [];
  const part = async (id, page) => (await api(`/user/installations/${id}/repositories?per_page=100&page=${page}`, token)).json();
  const lists = await Promise.all(places.map(async ({ id }) => {
    const first = await part(id, 1);
    const more = Math.min(3, Math.ceil((first.total_count ?? 0) / 100));
    const rest = await Promise.all(Array.from({ length: Math.max(0, more - 1) }, (_, n) => part(id, n + 2)));
    return [first, ...rest].flatMap((said) => said.repositories ?? []);
  }));
  const names = lists.flat().map((repo) => ({ name: repo.full_name, private: repo.private })).sort((a, b) => b.private - a.private || a.name.localeCompare(b.name));
  // GitHub has one screen for each account where the person adds or removes projects.
  return { repos: names, places: places.map((place) => ({ login: place.account?.login ?? "", all: place.repository_selection === "all", address: place.html_url })).filter((place) => place.address?.startsWith("https://github.com/")) };
}
/* Is it a private project that this person let us read? */
export async function isPrivate(token, name) {
  const reply = await api(`/repos/${name}`, token);
  return reply.ok && (await reply.json()).private === true;
}
export async function filesOf(token, name) {
  const reply = await api(`/repos/${name}/git/trees/HEAD?recursive=1`, token);
  return reply.ok ? (await reply.json()).tree.filter((row) => row.type === "blob").map((row) => row.path).slice(0, 20000) : null;
}
