#!/usr/bin/env python3
"""Create (or update) the Render web service for Factmill, from the public GitHub repo."""
import json
import os
import sys

import requests

API = "https://api.render.com/v1"
REPO = os.environ.get("RENDER_REPO", "https://github.com/Manohithsai/factmill")


def main():
    key = os.environ.get("RENDER_API_KEY")
    if not key:
        raise SystemExit("RENDER_API_KEY is not set")
    h = {"Authorization": f"Bearer {key}", "Content-Type": "application/json",
         "Accept": "application/json"}
    owners = requests.get(f"{API}/owners", headers=h, timeout=30).json()
    owner_id = (owners[0].get("owner") or owners[0]).get("id")
    print("owner:", owner_id)
    payload = {
        "type": "web_service",
        "name": "factmill",
        "ownerId": owner_id,
        "repo": REPO,
        "branch": "main",
        "autoDeploy": "yes",
        "serviceDetails": {
            "env": "python",
            "plan": "free",
            "region": "oregon",
            "healthCheckPath": "/healthz",
            "envSpecificDetails": {
                "buildCommand": "pip install -r requirements.txt",
                "startCommand": ("python scripts/seed_catalogue.py --jsonl "
                                 "deliverables/samples.jsonl --db data/catalogue.db && "
                                 "uvicorn factmill.service:app --host 0.0.0.0 --port $PORT"),
            },
        },
        "envVars": [
            {"key": "FACTMILL_MODEL", "value": os.environ.get("FACTMILL_MODEL",
                                                             "groq:openai/gpt-oss-20b")},
            {"key": "FACTMILL_JUDGE", "value": os.environ.get("FACTMILL_JUDGE",
                                                             "gemini:gemini-flash-lite-latest")},
            {"key": "GROQ_API_KEY", "value": os.environ.get("GROQ_API_KEY", "")},
            {"key": "GEMINI_API_KEY", "value": os.environ.get("GEMINI_API_KEY", "")},
        ],
    }
    r = requests.post(f"{API}/services", headers=h, json=payload, timeout=60)
    print("create:", r.status_code, r.text[:400])
    if r.status_code >= 400:
        sys.exit(1)
    svc = r.json().get("service", r.json())
    print("service id:", svc.get("id"))
    print("url:", svc.get("serviceDetails", {}).get("url") or svc.get("url"))


if __name__ == "__main__":
    main()
