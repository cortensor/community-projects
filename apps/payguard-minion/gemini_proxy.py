#!/usr/bin/env python3
"""Proxy lokal OpenAI-compatible -> Gemini native generateContent.

Kenapa ada: key Gemini tersimpan di Secure Vault dan hanya bisa
dipakai lewat surrogate pada header x-goog-api-key, sedangkan
OpenMinion bicara format OpenAI. Proxy ini menerjemahkan
chat/completions (termasuk tool calls) ke generateContent dan
sebaliknya. Key asli tidak pernah ada di file/env/log.
Untuk juri/repo publik, app.py cukup memakai GEMINI_API_KEY biasa
lewat provider gemini OpenMinion; proxy ini hanya untuk mesin ini.
"""
import json
import sys
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request

HOST = "generativelanguage.googleapis.com"
PORT = 8791
# Gemini mewajibkan thought_signature pada functionCall yang
# dikirim balik; simpan dari respons dan pasang lagi saat replay.
THOUGHT_SIGNATURES = {}


def clean_schema(node):
    if isinstance(node, dict):
        if "$ref" in node:
            return {"type": "string"}
        out = {}
        for k, v in node.items():
            if k in ("additionalProperties", "$schema", "$defs",
                     "definitions", "title", "default", "examples"):
                continue
            if k in ("anyOf", "oneOf", "allOf") and isinstance(v, list) and v:
                # Ambil varian non-null pertama; Gemini tidak kenal anyOf.
                pick = next((x for x in v if isinstance(x, dict)
                             and x.get("type") != "null"), v[0])
                merged = clean_schema(pick)
                if isinstance(merged, dict):
                    out.update(merged)
                continue
            out[k] = clean_schema(v)
        return out
    if isinstance(node, list):
        return [clean_schema(v) for v in node]
    return node


def to_gemini(payload):
    system, contents = [], []
    for msg in payload.get("messages", []):
        role, content = msg.get("role"), msg.get("content")
        if role == "system":
            system.append(content or "")
        elif role == "user":
            contents.append({"role": "user", "parts": [{"text": content or ""}]})
        elif role == "assistant":
            parts = []
            if content:
                parts.append({"text": content})
            for tc in msg.get("tool_calls") or []:
                fn = tc.get("function", {})
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                short = (fn.get("name") or "").split(":")[-1]
                part = {"functionCall": {"name": short, "args": args}}
                sig = (THOUGHT_SIGNATURES.get(
                    (fn.get("name"), json.dumps(args, sort_keys=True)))
                    or THOUGHT_SIGNATURES.get(short)
                    or THOUGHT_SIGNATURES.get("__last__"))
                if sig:
                    part["thoughtSignature"] = sig
                parts.append(part)
            contents.append({"role": "model", "parts": parts or [{"text": ""}]})
        elif role == "tool":
            contents.append({"role": "user", "parts": [{"functionResponse": {
                "name": (msg.get("name") or "tool").split(":")[-1],
                "response": {"result": content or ""}}}]})
    # Gemini ketat soal urutan turn: gabung role berurutan yang sama,
    # dan functionCall harus tepat setelah user/functionResponse.
    merged = []
    for item in contents:
        if merged and merged[-1]["role"] == item["role"]:
            merged[-1]["parts"].extend(item["parts"])
        else:
            merged.append({"role": item["role"], "parts": list(item["parts"])})
    contents = merged
    fixed = []
    for item in contents:
        has_fc = any("functionCall" in p for p in item["parts"])
        if has_fc and (not fixed or fixed[-1]["role"] != "user"):
            fixed.append({"role": "user", "parts": [{"text": "Continue."}]})
        fixed.append(item)
    contents = fixed
    body = {"contents": contents}
    if system:
        body["systemInstruction"] = {"parts": [{"text": "\n".join(system)}]}
    tools = payload.get("tools") or []
    if tools:
        decls = []
        for t in tools:
            fn = t.get("function", t)
            decls.append({"name": fn.get("name"),
                          "description": fn.get("description", ""),
                          "parameters": clean_schema(
                              fn.get("parameters") or {"type": "object", "properties": {}})})
        body["tools"] = [{"functionDeclarations": decls}]
    gen = {}
    if payload.get("temperature") is not None:
        gen["temperature"] = payload["temperature"]
    if payload.get("max_tokens"):
        gen["maxOutputTokens"] = payload["max_tokens"]
    rf = payload.get("response_format") or {}
    if rf.get("type") in ("json_object", "json_schema"):
        gen["responseMimeType"] = "application/json"
        schema = (rf.get("json_schema") or {}).get("schema")
        if schema:
            gen["responseSchema"] = schema
    if gen:
        body["generationConfig"] = gen
    return body


def to_openai(model, data):
    cand = (data.get("candidates") or [{}])[0]
    parts = (cand.get("content") or {}).get("parts") or []
    text, tool_calls = [], []
    for part in parts:
        if "text" in part:
            text.append(part["text"])
        if "functionCall" in part:
            fc = part["functionCall"]
            if part.get("thoughtSignature"):
                THOUGHT_SIGNATURES[(fc.get("name"), json.dumps(
                    fc.get("args") or {}, sort_keys=True))] = part["thoughtSignature"]
                THOUGHT_SIGNATURES[(fc.get("name") or "").split(":")[-1]] = \
                    part["thoughtSignature"]
                THOUGHT_SIGNATURES["__last__"] = part["thoughtSignature"]
            tool_calls.append({
                "id": "call_" + uuid.uuid4().hex[:12], "type": "function",
                "function": {"name": fc.get("name"),
                             "arguments": json.dumps(fc.get("args") or {})}})
    usage = data.get("usageMetadata") or {}
    return {
        "id": "chatcmpl-" + uuid.uuid4().hex[:12],
        "object": "chat.completion", "model": model,
        "choices": [{
            "index": 0,
            "message": {"role": "assistant",
                        "content": "".join(text) or None,
                        **({"tool_calls": tool_calls} if tool_calls else {})},
            "finish_reason": "tool_calls" if tool_calls else "stop"}],
        "usage": {"prompt_tokens": usage.get("promptTokenCount", 0),
                  "completion_tokens": usage.get("candidatesTokenCount", 0),
                  "total_tokens": usage.get("totalTokenCount", 0)}}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stderr.write("proxy: " + (fmt % args) + "\n")

    def _send(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send(200, {"object": "list", "data": [
            {"id": "gemini-3.1-flash-lite", "object": "model"}]})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._send(400, {"error": {"message": "invalid json"}})
        model = payload.get("model") or "gemini-3.1-flash-lite"
        body = json.dumps(to_gemini(payload)).encode()
        req = urllib.request.Request(
            f"https://{HOST}/v1beta/models/{model}:generateContent",
            data=body, method="POST",
            headers={"Content-Type": "application/json"})
        add_surrogate_to_request(req, "custom.gemini-hackathon", allowed_hosts=[HOST])
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                data = json.loads(resp.read())
            self._send(200, to_openai(model, data))
        except urllib.error.HTTPError as exc:
            self._send(exc.code, {"error": {"message": exc.read().decode()[:1000]}})
        except Exception as exc:  # noqa: BLE001
            self._send(502, {"error": {"message": f"proxy: {exc}"}})


if __name__ == "__main__":
    print(f"gemini proxy on 127.0.0.1:{PORT}", flush=True)
    HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
