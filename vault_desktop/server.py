"""Vault Desktop FastAPI Server (Localhost 127.0.0.1 Loopback Default)."""
from __future__ import annotations
import shutil, tempfile
from pathlib import Path
from typing import List, Optional
from fastapi import FastAPI, File, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from .engine import VaultEngine
from .ui import render_vault_desktop_html

def create_app(vault_root: Optional[str] = None) -> FastAPI:
    eng = VaultEngine(Path(vault_root) if vault_root else None)
    app = FastAPI(title="Vault Desktop", version="1.0.0", docs_url=None, redoc_url=None)
    app.state.engine = eng

    @app.get("/", response_class=HTMLResponse)
    async def index():
        return HTMLResponse(render_vault_desktop_html())

    @app.get("/api/health")
    async def health():
        return JSONResponse({"ok": True, "app": "Vault Desktop", "version": "1.0.0", "vault_root": str(eng.root)})

    @app.get("/api/vault/overview")
    async def overview():
        return JSONResponse(eng.overview())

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
