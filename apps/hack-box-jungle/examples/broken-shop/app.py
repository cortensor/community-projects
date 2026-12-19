"""Does not start on purpose: requests is used but missing from requirements.txt."""

import requests
from flask import Flask

app = Flask(__name__)


@app.get("/")
def home():
    return requests.get("https://example.com", timeout=5).text
