/* Small pieces of cryptography, all from the platform. */
const text = new TextEncoder();
const b64 = (bytes) => btoa(String.fromCharCode(...new Uint8Array(bytes)));
const raw = (value) => Uint8Array.from(atob(value), (c) => c.charCodeAt(0));

export const random = (bytes = 24) => b64(crypto.getRandomValues(new Uint8Array(bytes))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
export const hash = async (value) => [...new Uint8Array(await crypto.subtle.digest("SHA-256", text.encode(value)))].map((b) => b.toString(16).padStart(2, "0")).join("");
/* The address of a visitor is never kept: only a mark that cannot be turned back without our key. */
export async function mark(env, value) {
  const key = await crypto.subtle.importKey("raw", raw(env.VAULT_KEY), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return b64(await crypto.subtle.sign("HMAC", key, text.encode(value))).slice(0, 22);
}
const aes = (env) => crypto.subtle.importKey("raw", raw(env.VAULT_KEY), "AES-GCM", false, ["encrypt", "decrypt"]);
export async function lock(env, value) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  return `${b64(iv)}.${b64(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, await aes(env), text.encode(value)))}`;
}
export async function unlock(env, value) {
  const [iv, body] = value.split(".");
  return new TextDecoder().decode(await crypto.subtle.decrypt({ name: "AES-GCM", iv: raw(iv) }, await aes(env), raw(body)));
}
/* Compare without telling, by the time it takes, how much was right. */
export async function same(a, b) {
  const [x, y] = [await hash(a), await hash(b)];
  let different = 0;
  for (let i = 0; i < x.length; i += 1) different |= x.charCodeAt(i) ^ y.charCodeAt(i);
  return different === 0;
}
