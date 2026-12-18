# Vault Desktop

**Lean, local-first file organizer, 1:1 SHA-256 deduplicator, instant FTS5 search engine, and portable USB-C backup tool for Windows, macOS, and Linux PCs.**

Runs directly on your computer (`127.0.0.1`) with no cloud account required.

## Highlights

- **Streaming 4 MB SHA-256 Deduplication:** Hashes large multi-gigabyte videos and archives with flat memory usage and skips byte-identical duplicates automatically.
- **7-Pillar Auto-Organization:** Sorts imports into `Documents`, `Photos`, `Videos`, `Audio`, `Code_Data`, `Archives`, and `Other` by year.
- **Direct Local Disk Scanner:** Index or organize existing Windows (`C:\Users\...`), macOS (`~/Downloads`, `/Volumes/...`), and Linux folders directly.
- **Instant SQLite WAL + FTS5 Search:** Fast full-text filename, extension, and path lookup (`/` shortcut) plus live 3D spinning-globe work narration.
- **Duplicate Reclaimer & USB-C Snapshot Exporter:** Audit folders for duplicate waste and export verified snapshots with a `SHA256SUMS.txt` manifest.

## Run From Source (Windows / macOS / Linux)

```bash
pip install -r requirements.txt
python vault_app.py
```

## Build Native Standalone Executable

- **Windows (PowerShell):** `.\scripts\build_windows.ps1` -> `dist\Vault-Windows-x64.exe`
- **macOS:** `./scripts/build_macos.sh` -> `dist/Vault.app`
- **Linux:** `./scripts/build_linux.sh` -> `dist/Vault-Linux-x64.tar.gz`
