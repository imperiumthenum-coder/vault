$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
python -m pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --clean --noconsole --onefile --name "Vault-Windows-x64" vault_app.py
Write-Host "[OK] Built dist\Vault-Windows-x64.exe"
