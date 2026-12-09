"""Vercel entry point: /api/samples — same ASGI app, one route match away."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from index import app  # noqa: E402,F401

app = app
