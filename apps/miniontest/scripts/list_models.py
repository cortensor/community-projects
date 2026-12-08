"""Lista os modelos da sua conta. Uso: uv run python list_models.py [groq|openai]"""

import os
import sys

import httpx

PROVIDERS = {
    "groq": ("GROQ_API_KEY", "https://api.groq.com/openai/v1/models"),
    "openai": ("OPENAI_API_KEY", "https://api.openai.com/v1/models"),
}

provider = sys.argv[1] if len(sys.argv) > 1 else "groq"
env_var, url = PROVIDERS[provider]
key = os.environ.get(env_var)
if not key:
    sys.exit(f"erro: defina $env:{env_var} antes de rodar")

resp = httpx.get(url, headers={"Authorization": f"Bearer {key}"}, timeout=20)
resp.raise_for_status()
for model_id in sorted(m["id"] for m in resp.json()["data"]):
    print(model_id)
