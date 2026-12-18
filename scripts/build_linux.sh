#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m pip install -q fastapi uvicorn python-multipart pyinstaller
pyinstaller --noconfirm --clean --onefile --name "Vault-Linux-x64" vault_app.py
tar -czf dist/Vault-Linux-x64.tar.gz -C dist Vault-Linux-x64
echo "[OK] Built dist/Vault-Linux-x64.tar.gz"
