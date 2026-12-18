#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m pip install -q -r requirements.txt pyinstaller
pyinstaller --noconfirm --clean --windowed --name "Vault" vault_app.py
cd dist && ditto -c -k --sequesterRsrc --keepParent Vault.app Vault-macOS-$(uname -m).zip
echo "[OK] Built dist/Vault.app and dist/Vault-macOS-$(uname -m).zip"
