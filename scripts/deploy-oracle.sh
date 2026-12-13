#!/usr/bin/env bash
set -euo pipefail

REPO_URL="https://github.com/aliazizdbab/ali-tube.git"
APP_DIR="${HOME}/ali-tube"

echo "=========================================="
echo "   Ali Tube - Oracle Cloud Auto Deploy    "
echo "=========================================="

# 1. Install Docker & tools if missing
if ! command -v docker >/dev/null 2>&1; then
  echo "[1/5] Installing Docker..."
  sudo apt-get update -y
  sudo apt-get install -y ca-certificates curl gnupg unzip git
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER" || true
else
  echo "[1/5] Docker already installed."
  sudo apt-get update -y
  sudo apt-get install -y curl unzip git
fi

# 2. Open port 8080 in Oracle Ubuntu iptables/ufw firewall
echo "[2/5] Opening TCP port 8080 in OS firewall..."
if command -v ufw >/dev/null 2>&1 && sudo ufw status | grep -q "Status: active"; then
  sudo ufw allow 8080/tcp || true
fi
if command -v iptables >/dev/null 2>&1; then
  if ! sudo iptables -C INPUT -p tcp --dport 8080 -j ACCEPT 2>/dev/null; then
    sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 8080 -j ACCEPT || true
  fi
  if command -v netfilter-persistent >/dev/null 2>&1; then
    sudo netfilter-persistent save || true
  fi
fi

# 3. Clone or update repository
echo "[3/5] Cloning / updating Ali Tube..."
if [ -d "$APP_DIR/.git" ]; then
  cd "$APP_DIR"
  git pull --ff-only origin main
else
  git clone "$REPO_URL" "$APP_DIR"
  cd "$APP_DIR"
fi

# 4. Download latest compiled Web Panel from GitHub Releases
echo "[4/5] Fetching latest AliTube-Control-Web.zip from GitHub Releases..."
mkdir -p "$APP_DIR/web_panel" "$APP_DIR/data" "$APP_DIR/cookies" "$APP_DIR/downloads"
WEB_URL=$(curl -fsSL "https://api.github.com/repos/aliazizdbab/ali-tube/releases/latest" \
  | grep -Eo 'https://[^"]+AliTube-Control-Web\.zip' | head -n 1 || true)
if [ -n "$WEB_URL" ]; then
  curl -fsSL "$WEB_URL" -o /tmp/web_panel.zip
  rm -rf "$APP_DIR/web_panel"/*
  unzip -qo /tmp/web_panel.zip -d "$APP_DIR/web_panel"
  rm -f /tmp/web_panel.zip
  echo "    Web panel installed."
else
  echo "    Skipped web panel download (API still works cleanly for Android/Windows apps)."
fi

# 5. Prepare .env if missing
if [ ! -f "$APP_DIR/.env" ]; then
  cp "$APP_DIR/.env.example" "$APP_DIR/.env"
  echo ""
  echo "=========================================="
  echo "[!] Now edit .env with your BOT_TOKEN, ADMIN_IDS, and ADMIN_API_KEY:"
  echo "    nano $APP_DIR/.env"
  echo ""
  echo "Then start the bot with:"
  echo "    cd $APP_DIR && sudo docker compose up -d --build"
  echo "=========================================="
else
  echo "[5/5] Starting Ali Tube with Docker Compose..."
  sudo docker compose up -d --build
  PUBLIC_IP=$(curl -fsSL https://api.ipify.org || echo "<YOUR_SERVER_IP>")
  echo ""
  echo "=========================================="
  echo "  Ali Tube is LIVE 24/7 on Oracle Cloud!  "
  echo "  Control App URL: http://${PUBLIC_IP}:8080"
  echo "  View logs: sudo docker compose logs -f  "
  echo "=========================================="
fi
