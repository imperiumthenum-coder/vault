"""Vault Desktop FastAPI Server (Localhost 127.0.0.1 Loopback Default)."""
from __future__ import annotations
import os, platform, shutil, subprocess, tempfile, threading, time
from pathlib import Path
from typing import Callable, Dict, List, Optional
from fastapi import FastAPI, File, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from .engine import VaultEngine
from .ui import render_vault_desktop_html

def native_pick_folder(prompt: str = "Select Folder") -> str:
    sys_name = platform.system()
    try:
        if sys_name == "Darwin":
            scr = f'POSIX path of (choose folder with prompt "{prompt}")'
            r = subprocess.run(["osascript", "-e", scr], capture_output=True, text=True, timeout=120)
            if r.returncode == 0:
                return r.stdout.strip()
        elif sys_name == "Windows":
            ps = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$f = New-Object System.Windows.Forms.FolderBrowserDialog; "
                f"$f.Description = '{prompt}'; $f.ShowNewFolderButton = $true; "
                "if ($f.ShowDialog() -eq 'OK') { Write-Output $f.SelectedPath }"
            )
            r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", ps], capture_output=True, text=True, timeout=120)
            if r.returncode == 0:
                return r.stdout.strip()
        else:
            for cmd in (
                ["zenity", "--file-selection", "--directory", f"--title={prompt}"],
                ["kdialog", "--getexistingdirectory", str(Path.home())],
            ):
                if shutil.which(cmd[0]):
                    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
                    if r.returncode == 0:
                        return r.stdout.strip()
    except Exception:
        pass
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        sel = filedialog.askdirectory(title=prompt)
        root.destroy()
        return sel or ""
    except Exception:
        return ""

def create_app(vault_root: Optional[str] = None, on_shutdown: Optional[Callable[[], None]] = None) -> FastAPI:
    eng = VaultEngine(Path(vault_root) if vault_root else None)
    app = FastAPI(title="Vault Desktop", version="1.0.0", docs_url=None, redoc_url=None)
    app.state.engine = eng
    app.state.clients: Dict[str, float] = {}
    app.state.ever_connected = False

    @app.get("/", response_class=HTMLResponse)
    async def index():
        return HTMLResponse(render_vault_desktop_html())

    @app.get("/api/health")
    async def health():
        return JSONResponse({"ok": True, "app": "Vault Desktop", "version": "1.0.0", "vault_root": str(eng.root)})

    @app.get("/api/vault/overview")
    async def overview():
        return JSONResponse(eng.overview())

    @app.post("/api/vault/pick-folder")
    async def pick_folder(request: Request):
        body = await request.json()
        chosen = native_pick_folder(str(body.get("prompt") or "Select Folder"))
        return JSONResponse({"ok": bool(chosen), "path": chosen})

    @app.post("/api/vault/heartbeat")
    async def heartbeat(cid: str = "default"):
        app.state.clients[cid] = time.time()
        app.state.ever_connected = True
        return JSONResponse({"ok": True})

    @app.post("/api/vault/client-close")
    async def client_close(cid: str = "default"):
        app.state.clients.pop(cid, None)
        if on_shutdown and app.state.ever_connected and not app.state.clients:
            def _delayed_check():
                time.sleep(6.0)
                if not app.state.clients and on_shutdown:
                    on_shutdown()
            threading.Thread(target=_delayed_check, daemon=True).start()
        return JSONResponse({"ok": True})

    @app.post("/api/vault/shutdown")
    async def shutdown():
        if on_shutdown:
            threading.Thread(target=lambda: (time.sleep(0.25), on_shutdown()), daemon=True).start()
        return JSONResponse({"ok": True, "shutting_down": True})

    @app.post("/api/vault/set-root")
    async def set_root(request: Request):
        body = await request.json()
        return JSONResponse(eng.set_root(str(body.get("vault_root") or "")))

    @app.post("/api/vault/import-upload")
    async def import_upload(files: List[UploadFile] = File(...)):
        imported = dups = 0
        tmp_dir = Path(tempfile.mkdtemp(prefix="vault_up_"))
        try:
            for uf in files:
                dst = tmp_dir / Path(uf.filename or "upload.bin").name
                with dst.open("wb") as out:
                    shutil.copyfileobj(uf.file, out)
                res = eng.ingest_file(dst, move_file=True, source_hint="drag_drop")
                if res.get("status") == "imported":
                    imported += 1
                elif res.get("status") == "duplicate_skipped":
                    dups += 1
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        return JSONResponse({"ok": True, "imported": imported, "duplicates_skipped": dups})

    @app.post("/api/vault/scan-folder")
    async def scan_folder(request: Request):
        body = await request.json()
        return JSONResponse(eng.scan_folder(str(body.get("folder") or ""), copy_into_vault=bool(body.get("copy_into_vault", True))))

    @app.get("/api/vault/search")
    async def search(q: str = "", pillar: str = ""):
        return JSONResponse({"ok": True, "items": eng.search(query=q, pillar=pillar)})

    @app.post("/api/vault/duplicates")
    async def duplicates(request: Request):
        body = await request.json()
        return JSONResponse(eng.scan_folder_duplicates(str(body.get("folder") or "")))

    @app.post("/api/vault/export-snapshot")
    async def export_snapshot(request: Request):
        body = await request.json()
        return JSONResponse(eng.export_snapshot_manifest(str(body.get("target_dir") or "")))

    return app
