#!/usr/bin/env python3
"""Deploy the prototype to a Hugging Face Docker Space.

Creates the Space if it does not exist, pushes the repository, and sets the model keys as
Space secrets so the deployed app can generate live. Reads HF_TOKEN and the provider keys
from the environment; nothing secret is written into the repository.
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
API = "https://huggingface.co/api"


def run(cmd, cwd=None):
    print("$", " ".join(cmd))
    p = subprocess.run(cmd, cwd=cwd, text=True, capture_output=True)
    if p.returncode != 0:
        print(p.stdout[-2000:]); print(p.stderr[-2000:])
        raise SystemExit(f"command failed: {cmd[0]}")
    return p.stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default="factmill")
    ap.add_argument("--private", action="store_true")
    args = ap.parse_args()
    token = os.environ.get("HF_TOKEN")
    if not token:
        raise SystemExit("HF_TOKEN is not set")
    h = {"Authorization": f"Bearer {token}"}
    who = requests.get(f"{API}/whoami-v2", headers=h, timeout=30).json()
    user = who.get("name")
    print("user:", user)

    r = requests.post(f"{API}/repos/create", headers=h, timeout=60,
                      json={"name": args.repo, "type": "space", "sdk": "docker",
                            "private": bool(args.private), "exist_ok": True})
    print("create:", r.status_code, r.text[:200])

    work = Path(tempfile.mkdtemp()) / args.repo
    url = f"https://user:{token}@huggingface.co/spaces/{user}/{args.repo}"
    run(["git", "clone", url, str(work)])
    ignore = shutil.ignore_patterns("cache", "*.db", "__pycache__", ".git", "logs", ".env",
                                    "*.pyc", "demo")
    for item in ["factmill", "scripts", "data", "docs", "deliverables", "README.md",
                 "requirements.txt", "Dockerfile", ".gitignore", ".dockerignore", "tests"]:
        src = ROOT / item
        if not src.exists():
            continue
        dst = work / item
        if dst.exists():
            shutil.rmtree(dst) if dst.is_dir() else dst.unlink()
        if src.is_dir():
            shutil.copytree(src, dst, ignore=ignore)
        else:
            shutil.copy2(src, dst)
    # The Space needs the measured run inside the image to seed the catalogue at build time.
    run(["git", "add", "-A"], cwd=work)
    run(["git", "-c", "user.email=deploy@factmill", "-c", "user.name=factmill",
         "commit", "-m", "Factmill: verified fun facts pipeline, catalogue and benchmark"],
        cwd=work)
    run(["git", "push", "origin", "HEAD:main"], cwd=work)

    for key in ("GROQ_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY", "FACTMILL_MODEL",
                "FACTMILL_JUDGE"):
        val = os.environ.get(key)
        if not val:
            continue
        rs = requests.post(f"{API}/spaces/{user}/{args.repo}/secrets", headers=h, timeout=60,
                           json={"key": key, "value": val})
        print("secret", key, rs.status_code)
    print(f"\nSpace: https://huggingface.co/spaces/{user}/{args.repo}")
    print(f"App:   https://{user}-{args.repo}.hf.space")


if __name__ == "__main__":
    main()
