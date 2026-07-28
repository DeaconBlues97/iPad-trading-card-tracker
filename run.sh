#!/usr/bin/env bash
# One-command launcher for the card tracker.
#
#   ./run.sh            HTTPS on port 8443 (self-signed cert; needed for the
#                       live camera on your phone) serving the built frontend
#   ./run.sh --http     plain HTTP on port 8000 (desktop / native-camera mode)
#   ./run.sh --dev      backend on :8000 + instructions for the Vite dev server
#   ./run.sh --rebuild  force a frontend rebuild first
set -euo pipefail
cd "$(dirname "$0")"

MODE="https"
REBUILD=0
for arg in "$@"; do
  case "$arg" in
    --http) MODE="http" ;;
    --dev) MODE="dev" ;;
    --rebuild) REBUILD=1 ;;
    *) echo "Unknown option: $arg"; exit 1 ;;
  esac
done

# ---------- python env ----------
if [ ! -d .venv ]; then
  echo "Creating Python virtualenv..."
  python3 -m venv .venv
fi
if ! .venv/bin/python -c "import fastapi, cv2, anthropic" 2>/dev/null; then
  echo "Installing Python dependencies..."
  .venv/bin/pip install -q -r backend/requirements.txt
fi

# ---------- env file ----------
if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from .env.example — add your API keys there."
fi

# ---------- frontend build ----------
if [ "$MODE" != "dev" ]; then
  if [ ! -d frontend/dist ] || [ "$REBUILD" = 1 ]; then
    echo "Building frontend..."
    (cd frontend && npm install --no-audit --no-fund && npm run build)
  fi
fi

# ---------- LAN address ----------
LAN_IP="$(python3 - <<'PY'
import socket
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
try:
    s.connect(("10.255.255.255", 1))
    print(s.getsockname()[0])
except Exception:
    print("127.0.0.1")
finally:
    s.close()
PY
)"

run_uvicorn() {
  cd backend
  exec ../.venv/bin/uvicorn app.main:app "$@"
}

if [ "$MODE" = "dev" ]; then
  echo "Backend:  http://localhost:8000  (API only)"
  echo "Frontend: run 'cd frontend && npm run dev' in another terminal (http://localhost:5173)"
  run_uvicorn --host 0.0.0.0 --port 8000 --reload
elif [ "$MODE" = "http" ]; then
  echo
  echo "  Open:  http://localhost:8000   (this machine)"
  echo "         http://$LAN_IP:8000   (phone — native camera only, no live preview)"
  echo
  run_uvicorn --host 0.0.0.0 --port 8000
else
  # ---------- self-signed cert (regenerated if the LAN IP changed) ----------
  mkdir -p certs
  CERT=certs/cardtracker.crt
  KEY=certs/cardtracker.key
  if [ ! -f "$CERT" ] || ! openssl x509 -in "$CERT" -noout -text | grep -q "IP Address:$LAN_IP"; then
    echo "Generating self-signed certificate for $LAN_IP ..."
    openssl req -x509 -newkey rsa:2048 -sha256 -nodes -days 825 \
      -keyout "$KEY" -out "$CERT" \
      -subj "/CN=card-tracker.local" \
      -addext "subjectAltName=DNS:localhost,IP:127.0.0.1,IP:$LAN_IP" 2>/dev/null
  fi
  echo
  echo "  Open:  https://localhost:8443   (this machine)"
  echo "         https://$LAN_IP:8443   (your phone, same Wi-Fi)"
  echo
  echo "  First time on the phone: Safari will warn about the certificate —"
  echo "  tap 'Show Details' -> 'visit this website'. After that the live"
  echo "  camera capture works. See README for optionally trusting the cert."
  echo
  run_uvicorn --host 0.0.0.0 --port 8443 \
    --ssl-certfile "../$CERT" --ssl-keyfile "../$KEY"
fi
