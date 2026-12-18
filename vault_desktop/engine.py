"""Cross-Platform Vault Engine (Windows, macOS, Linux): SHA-256 Dedup, 7-Pillar Organizer, FTS5 Search & USB-C Backup."""
from __future__ import annotations
import contextlib, datetime as dt, hashlib, json, math, os, platform, re, shutil, sqlite3, string, time
from pathlib import Path
from typing import Any, Dict, List, Optional

PILLARS: Dict[str, set[str]] = {
    "Documents": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".md", ".rtf", ".csv", ".tsv", ".epub", ".odt", ".pages", ".numbers"},
    "Photos": {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".svg", ".raw", ".cr2", ".nef", ".arw", ".dng"},
    "Videos": {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".wmv", ".flv", ".mpeg", ".mpg", ".mts"},
    "Audio": {".mp3", ".m4a", ".flac", ".wav", ".aac", ".ogg", ".opus", ".wma", ".aiff"},
    "Code_Data": {".py", ".js", ".ts", ".tsx", ".jsx", ".rs", ".go", ".c", ".cpp", ".h", ".cs", ".java", ".sql", ".json", ".yaml", ".yml", ".toml", ".xml", ".sh", ".ps1", ".html", ".css"},
    "Archives": {".zip", ".7z", ".rar", ".tar", ".gz", ".bz2", ".xz", ".zst", ".dmg", ".iso", ".pkg"},
}
PRECOMP_EXTS = PILLARS["Photos"] | PILLARS["Videos"] | PILLARS["Audio"] | PILLARS["Archives"] | {".pdf", ".docx", ".xlsx", ".pptx", ".epub"}

def default_vault_root() -> Path:
    env_p = os.environ.get("VAULT_HOME", "").strip()
    if env_p:
        return Path(env_p).expanduser().resolve()
    return (Path.home() / "Vault").resolve()

def classify_pillar(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    for pillar, exts in PILLARS.items():
        if ext in exts:
            return pillar
    return "Other"

def sha256_file(path: Path, chunk_size: int = 4 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            blk = f.read(chunk_size)
            if not blk:
                break
            h.update(blk)
    return h.hexdigest()

def detect_removable_drives() -> List[Dict[str, Any]]:
    drives: List[Dict[str, Any]] = []
    sys_name = platform.system()
    candidates: List[Path] = []
    if sys_name == "Windows":
        sys_drive = os.environ.get("SystemDrive", "C:").upper().rstrip("\\/")
        for letter in string.ascii_uppercase:
            dp = f"{letter}:"
            if dp == sys_drive:
                continue
            p = Path(f"{dp}\\")
            if p.exists():
                candidates.append(p)
    elif sys_name == "Darwin":
        skip = {"Macintosh HD", "Macintosh HD - Data", "Recovery", "Preboot", "VM", "Update"}
        vol = Path("/Volumes")
        if vol.exists():
            for d in sorted(vol.iterdir()):
                if d.is_dir() and d.name not in skip and not d.name.startswith("."):
                    candidates.append(d)
    else:
        for base in (Path("/media"), Path("/mnt"), Path("/run/media")):
            if base.exists():
                for sub in sorted(base.glob("*")):
                    if sub.is_dir():
                        candidates.append(sub)
                        for child in sorted(sub.glob("*")):
                            if child.is_dir():
                                candidates.append(child)
    seen = set()
    for c in candidates:
        try:
            rp = str(c.resolve())
            if rp in seen:
                continue
            seen.add(rp)
            du = shutil.disk_usage(c)
            if du.total > 0:
                drives.append({
                    "name": c.name or str(c),
                    "path": str(c),
                    "total_gb": round(du.total / (1024 ** 3), 1),
                    "free_gb": round(du.free / (1024 ** 3), 1),
                })
        except Exception:
            pass
    return drives


class VaultEngine:
    def __init__(self, root: Optional[Path] = None) -> None:
        self.config_path = Path.home() / ".vault_desktop.json"
        saved_root = ""
        if root is None and self.config_path.is_file():
            try:
                saved_root = json.loads(self.config_path.read_text(encoding="utf-8")).get("vault_root", "")
            except Exception:
                saved_root = ""
        self.root = Path(root or saved_root or default_vault_root()).expanduser().resolve()
        self._init_storage()

    def set_root(self, new_root: str) -> Dict[str, Any]:
        self.root = Path(new_root).expanduser().resolve()
        self._init_storage()
        try:
            self.config_path.write_text(json.dumps({"vault_root": str(self.root)}, indent=2), encoding="utf-8")
        except Exception:
            pass
        return self.overview()

    def _init_storage(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        for p in list(PILLARS.keys()) + ["Other"]:
            (self.root / p).mkdir(parents=True, exist_ok=True)
        self.meta_dir = self.root / ".vault"
        self.meta_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.meta_dir / "vault_catalog.sqlite3"
        with self._conn() as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA synchronous=NORMAL")
            con.execute("""
                CREATE TABLE IF NOT EXISTS vault_files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sha256 TEXT UNIQUE NOT NULL,
                    filename TEXT NOT NULL,
                    ext TEXT NOT NULL,
                    pillar TEXT NOT NULL,
                    rel_path TEXT NOT NULL,
                    abs_path TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    mtime REAL NOT NULL,
                    added_at TEXT NOT NULL,
                    source_hint TEXT DEFAULT ''
                )
            """)
            con.execute("CREATE INDEX IF NOT EXISTS idx_vf_pillar ON vault_files(pillar)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_vf_size ON vault_files(size_bytes DESC)")
            con.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS vault_fts USING fts5(
                    filename, pillar, rel_path, ext, source_hint, content='vault_files', content_rowid='id'
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS vault_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    detail TEXT NOT NULL
                )
            """)
            con.commit()

    @contextlib.contextmanager
    def _conn(self):
        con = sqlite3.connect(str(self.db_path), timeout=15.0)
        con.row_factory = sqlite3.Row
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def _log(self, con: sqlite3.Connection, kind: str, detail: str) -> None:
        now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        con.execute("INSERT INTO vault_events(ts, kind, detail) VALUES (?,?,?)", (now, kind, detail[:300]))

    def _unique_dest(self, dest_dir: Path, filename: str, digest: str) -> Path:
        clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(filename).name).strip() or f"file_{digest[:8]}"
        cand = dest_dir / clean
        if not cand.exists():
            return cand
        return dest_dir / f"{cand.stem}_{digest[:8]}{cand.suffix}"

    def ingest_file(self, src_path: Path, move_file: bool = False, source_hint: str = "local") -> Dict[str, Any]:
        src = src_path.expanduser().resolve()
        if not src.is_file():
            return {"ok": False, "status": "missing", "path": str(src)}
        digest = sha256_file(src)
        sz = src.stat().st_size
        with self._conn() as con:
            dup = con.execute("SELECT id, rel_path FROM vault_files WHERE sha256=?", (digest,)).fetchone()
            if dup:
                return {"ok": True, "status": "duplicate_skipped", "sha256": digest, "existing_path": dup["rel_path"], "bytes_saved": sz}
            pillar = classify_pillar(src.name)
            if str(src).startswith(str(self.root) + os.sep):
                dst = src
            else:
                year_dir = dt.datetime.fromtimestamp(src.stat().st_mtime).strftime("%Y")
                target_dir = self.root / pillar / year_dir
                target_dir.mkdir(parents=True, exist_ok=True)
                dst = self._unique_dest(target_dir, src.name, digest)
                if move_file:
                    shutil.move(str(src), str(dst))
                else:
                    shutil.copy2(str(src), str(dst))
            rel = str(dst.relative_to(self.root)).replace("\\", "/")
            now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            ext = dst.suffix.lower()
            cur = con.execute(
                """INSERT INTO vault_files(sha256, filename, ext, pillar, rel_path, abs_path, size_bytes, mtime, added_at, source_hint)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (digest, dst.name, ext, pillar, rel, str(dst), sz, dst.stat().st_mtime, now, source_hint),
            )
            rid = cur.lastrowid
            con.execute(
                "INSERT INTO vault_fts(rowid, filename, pillar, rel_path, ext, source_hint) VALUES (?,?,?,?,?,?)",
                (rid, dst.name, pillar, rel, ext, source_hint),
            )
            self._log(con, "IMPORT", f"[{pillar}] {dst.name} ({round(sz / 1048576.0, 2)} MiB)")
            con.commit()
            return {"ok": True, "status": "imported", "id": rid, "pillar": pillar, "rel_path": rel, "sha256": digest, "size_bytes": sz}

    def scan_folder(self, folder_path: str, copy_into_vault: bool = True, move_files: bool = False) -> Dict[str, Any]:
        target = Path(folder_path).expanduser().resolve()
        if not target.is_dir():
            return {"ok": False, "error": f"Folder not found: {folder_path}"}
        t0 = time.perf_counter()
        imported = skipped_dups = errors = bytes_added = bytes_saved = 0
        for root, dirs, files in os.walk(target):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in {".vault", "node_modules", "__pycache__", "$RECYCLE.BIN", "System Volume Information"}]
            for fn in files:
                if fn.startswith(".") or fn in {"Thumbs.db", "desktop.ini"}:
                    continue
                fp = Path(root) / fn
                try:
                    if copy_into_vault or str(fp).startswith(str(self.root)):
                        res = self.ingest_file(fp, move_file=move_files, source_hint=str(target))
                    else:
                        digest = sha256_file(fp)
                        sz = fp.stat().st_size
                        with self._conn() as con:
                            dup = con.execute("SELECT id FROM vault_files WHERE sha256=?", (digest,)).fetchone()
                            if dup:
                                res = {"status": "duplicate_skipped", "bytes_saved": sz}
                            else:
                                pil = classify_pillar(fp.name)
                                now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                                cur = con.execute(
                                    "INSERT INTO vault_files(sha256, filename, ext, pillar, rel_path, abs_path, size_bytes, mtime, added_at, source_hint) VALUES (?,?,?,?,?,?,?,?,?,?)",
                                    (digest, fp.name, fp.suffix.lower(), pil, str(fp), str(fp), sz, fp.stat().st_mtime, now, "indexed_in_place"),
                                )
                                con.execute("INSERT INTO vault_fts(rowid, filename, pillar, rel_path, ext, source_hint) VALUES (?,?,?,?,?,?)", (cur.lastrowid, fp.name, pil, str(fp), fp.suffix.lower(), "indexed_in_place"))
                                con.commit()
                                res = {"status": "imported", "size_bytes": sz}
                    if res.get("status") == "imported":
                        imported += 1
                        bytes_added += int(res.get("size_bytes", 0))
                    elif res.get("status") == "duplicate_skipped":
                        skipped_dups += 1
                        bytes_saved += int(res.get("bytes_saved", 0))
                except Exception:
                    errors += 1
        elapsed = round(time.perf_counter() - t0, 2)
        with self._conn() as con:
            self._log(con, "SCAN", f"Scanned {target.name}: +{imported} imported, {skipped_dups} duplicates skipped ({round(bytes_saved/1048576.0, 2)} MiB saved) in {elapsed}s")
            con.commit()
        return {
            "ok": True, "folder": str(target), "imported": imported, "duplicates_skipped": skipped_dups,
            "errors": errors, "added_mb": round(bytes_added / 1048576.0, 2),
            "saved_mb": round(bytes_saved / 1048576.0, 2), "elapsed_sec": elapsed,
        }

    def scan_folder_duplicates(self, folder_path: str) -> Dict[str, Any]:
        target = Path(folder_path).expanduser().resolve()
        if not target.is_dir():
            return {"ok": False, "error": f"Folder not found: {folder_path}"}
        by_size: Dict[int, List[Path]] = {}
        for root, dirs, files in os.walk(target):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d != ".vault"]
            for fn in files:
                if fn.startswith("."):
                    continue
                fp = Path(root) / fn
                try:
                    sz = fp.stat().st_size
                    if sz > 0:
                        by_size.setdefault(sz, []).append(fp)
                except Exception:
                    pass
        groups = []
        reclaim_bytes = 0
        for sz, paths in by_size.items():
            if len(paths) < 2:
                continue
            by_hash: Dict[str, List[str]] = {}
            for p in paths:
                try:
                    by_hash.setdefault(sha256_file(p), []).append(str(p))
                except Exception:
                    pass
            for dg, hpaths in by_hash.items():
                if len(hpaths) > 1:
                    waste = sz * (len(hpaths) - 1)
                    reclaim_bytes += waste
                    groups.append({"sha256": dg[:16], "count": len(hpaths), "each_mb": round(sz / 1048576.0, 2), "reclaim_mb": round(waste / 1048576.0, 2), "paths": hpaths[:10]})
        groups.sort(key=lambda g: g["reclaim_mb"], reverse=True)
        return {"ok": True, "folder": str(target), "duplicate_groups": len(groups), "reclaimable_mb": round(reclaim_bytes / 1048576.0, 2), "groups": groups[:60]}

    def search(self, query: str = "", pillar: str = "", limit: int = 120) -> List[Dict[str, Any]]:
        q = query.strip()
        with self._conn() as con:
            if q:
                safe_q = " ".join(f'"{tok}"*' for tok in re.findall(r"[A-Za-z0-9._-]+", q)[:8])
                sql = "SELECT vf.* FROM vault_fts fts JOIN vault_files vf ON vf.id = fts.rowid WHERE vault_fts MATCH ?"
                params: List[Any] = [safe_q]
                if pillar:
                    sql += " AND vf.pillar = ?"
                    params.append(pillar)
                sql += " ORDER BY vf.id DESC LIMIT ?"
                params.append(limit)
                try:
                    return [dict(r) for r in con.execute(sql, params)]
                except Exception:
                    pass
            sql2 = "SELECT * FROM vault_files WHERE 1=1"
            p2: List[Any] = []
            if pillar:
                sql2 += " AND pillar = ?"
                p2.append(pillar)
            if q:
                sql2 += " AND (filename LIKE ? OR rel_path LIKE ?)"
                p2.extend([f"%{q}%", f"%{q}%"])
            sql2 += " ORDER BY id DESC LIMIT ?"
            p2.append(limit)
            return [dict(r) for r in con.execute(sql2, p2)]

    def export_snapshot_manifest(self, target_dir: str) -> Dict[str, Any]:
        dst_root = Path(target_dir).expanduser().resolve()
        dst_root.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        snap_dir = dst_root / f"Vault_Snapshot_{stamp}"
        snap_dir.mkdir(parents=True, exist_ok=True)
        copied = 0
        manifest_lines = []
        with self._conn() as con:
            rows = [dict(r) for r in con.execute("SELECT * FROM vault_files ORDER BY pillar, filename")]
        for r in rows:
            sp_f = Path(r["abs_path"])
            if not sp_f.is_file():
                continue
            rel = r["rel_path"] if not Path(r["rel_path"]).is_absolute() else f"{r['pillar']}/{sp_f.name}"
            dp_f = snap_dir / rel
            dp_f.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(sp_f), str(dp_f))
            manifest_lines.append(f"{r['sha256']}  {rel}")
            copied += 1
        (snap_dir / "SHA256SUMS.txt").write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")
        return {"ok": True, "snapshot_dir": str(snap_dir), "files_exported": copied, "manifest": str(snap_dir / "SHA256SUMS.txt")}

    def overview(self) -> Dict[str, Any]:
        with self._conn() as con:
            tot = con.execute("SELECT COUNT(*) AS c, COALESCE(SUM(size_bytes),0) AS b FROM vault_files").fetchone()
            total_files = int(tot["c"] or 0)
            total_bytes = int(tot["b"] or 0)
            by_pil = {p: {"files": 0, "bytes": 0, "mb": 0.0} for p in list(PILLARS.keys()) + ["Other"]}
            for r in con.execute("SELECT pillar, COUNT(*) AS c, COALESCE(SUM(size_bytes),0) AS b FROM vault_files GROUP BY pillar"):
                by_pil[r["pillar"]] = {"files": int(r["c"]), "bytes": int(r["b"]), "mb": round(int(r["b"]) / 1048576.0, 2)}
            est_comp = 0
            for r in con.execute("SELECT ext, COALESCE(SUM(size_bytes),0) AS b FROM vault_files GROUP BY ext"):
                ratio = 0.96 if (r["ext"] or "") in PRECOMP_EXTS else 0.54
                est_comp += int(int(r["b"]) * ratio)
            events = [dict(r) for r in con.execute("SELECT * FROM vault_events ORDER BY id DESC LIMIT 25")]
        du = shutil.disk_usage(self.root)
        enc_gib = round(est_comp / (1024 ** 3), 2)
        usbc_512 = max(1, int(math.ceil(max(0.01, enc_gib) / 435.0)))
        return {
            "ok": True,
            "app": "Vault Desktop",
            "version": "1.0.0",
            "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
            "vault_root": str(self.root),
            "total_files": total_files,
            "total_mb": round(total_bytes / 1048576.0, 2),
            "total_gib": round(total_bytes / (1024 ** 3), 3),
            "disk_free_gib": round(du.free / (1024 ** 3), 1),
            "disk_total_gib": round(du.total / (1024 ** 3), 1),
            "pillars": by_pil,
            "backup_plan": {
                "estimated_archive_gib": enc_gib,
                "usbc_512gb_drives_needed": usbc_512,
                "removable_drives": detect_removable_drives(),
            },
            "events": events,
        }
