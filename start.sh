#!/bin/sh
# Builds the screens if needed and starts Khata Saathi on http://localhost:8000 (or PORT)
set -e
cd "$(dirname "$0")"
missing=""
for tool in uv npm tesseract; do command -v "$tool" >/dev/null 2>&1 || missing="$missing $tool"; done
if [ -n "$missing" ]; then
  echo "Missing:$missing. Install with:  brew install uv node tesseract pango   (see README.md)"
  exit 1
fi
[ -n "${GROQ_API_KEY:-}" ] || grep -qs '^GROQ_API_KEY=.' .env || echo "No GROQ_API_KEY: the AI reader will use recorded answers (fine for the demo)."
cd frontend
[ -d node_modules ] || npm ci
npm run build
cd ../backend
echo "Open http://localhost:${PORT:-8000}   (demo sign-in: anita / 2468)"
[ "${HOST:-}" = "0.0.0.0" ] && echo "Phones on the same wifi: http://$(ipconfig getifaddr en0 2>/dev/null || echo this-computer):${PORT:-8000}"
exec uv run uvicorn app.server:app --host "${HOST:-127.0.0.1}" --port "${PORT:-8000}"
