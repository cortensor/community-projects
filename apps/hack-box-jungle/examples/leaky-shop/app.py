"""A small shop with mistakes left in on purpose. Never deploy it."""

import subprocess

import requests
from flask import Flask, request

app = Flask(__name__)


@app.get("/")
def home():
    return '<h1>Leaky shop</h1><a href="/search?q=hat">Search</a> <a href="/total?items=2">Total</a>'


@app.get("/search")
def search():
    return "<p>Nothing found for " + request.args.get("q", "") + "</p>"


@app.get("/total")
def total():
    return str(int(request.args["items"]) * 10)


@app.get("/ping")
def ping():
    host = request.args["host"]
    return subprocess.run("ping -c1 " + host, shell=True, capture_output=True).stdout


@app.get("/price")
def price():
    return requests.get("https://prices.example.com/today", verify=False).text


def version():
    # Looks alike, but the text is fixed, so nobody can change the command.
    return subprocess.run("git describe --tags", shell=True, capture_output=True).stdout
