#!/usr/bin/env bash
# Push the committed tree to GitHub and create the Render service from it.
# Needs GH_TOKEN (classic token with the repo scope) and RENDER_API_KEY in the environment.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${GH_TOKEN:?set GH_TOKEN}"
USER_NAME="${GH_USER:-Manohithsai}"
REPO="${GH_REPO:-factmill}"

echo "== creating repo if needed"
curl -sS -o /tmp/repo.json -w "%{http_code}\n" -X POST https://api.github.com/user/repos \
  -H "Authorization: Bearer $GH_TOKEN" -H "Accept: application/vnd.github+json" \
  -d "{\"name\":\"$REPO\",\"private\":false,\"description\":\"Verified fun facts at scale: evidence-first pipeline, catalogue, benchmark\"}" || true
cat /tmp/repo.json | head -c 300; echo

echo "== pushing"
git remote remove origin 2>/dev/null || true
git remote add origin "https://x-access-token:$GH_TOKEN@github.com/$USER_NAME/$REPO.git"
git push -u origin HEAD:main

echo "== render"
RENDER_REPO="https://github.com/$USER_NAME/$REPO" python3 scripts/deploy_render.py
