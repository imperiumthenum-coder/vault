#!/usr/bin/env python3
"""Vault Desktop Standalone Launcher for Windows, macOS & Linux PC."""
from __future__ import annotations
import argparse, os, platform, shutil, socket, subprocess, threading, time, urllib.request, webbrowser
import uvicorn
from vault_desktop.server import create_app

def pick_free_port(preferred: int = 8770) -> int:
    for p in [preferred] + list(range(8771, 8810)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])

def wait_ready(url: str, timeout_s: float = 8.0) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        try:
            if urllib.request.urlopen(url + "/api/health", timeout=1.0).status == 200:
                return True
        except Exception:
            time.sleep(0.12)
    return False

def open_chromeless_app_window(url: str) -> bool:
    sys_name = platform.system()
    candidates = []
    if sys_name == "Windows":
        for env_k in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            base = os.environ.get(env_k, "")
            if base:
                candidates.extend([
                    os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"),
                    os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"),
                ])
    elif sys_name == "Darwin":
        candidates.extend([
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ])
    else:
        for b in ("chromium", "chromium-browser", "google-chrome", "microsoft-edge"):
            found = shutil.which(b)
            if found:
                candidates.append(found)
    for exe in candidates:
        if os.path.isfile(exe):
            try:
                subprocess.Popen([exe, f"--app={url}", "--window-size=1260,820"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True
            except Exception:
                pass
    webbrowser.open(url)
    return True

def main() -> None:
    ap = argparse.ArgumentParser(description="Vault Desktop — Standalone Local File Organizer & SHA-256 Archive")
    ap.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    ap.add_argument("--port", type=int, default=0, help="Port (0 = auto-select free port)")
    ap.add_argument("--vault", default="", help="Custom Vault directory path (default: ~/Vault)")
    ap.add_argument("--headless", action="store_true", help="Run server without opening a desktop window")
    args = ap.parse_args()

    port = args.port or pick_free_port(8770)
    url = f"http://{args.host}:{port}"
    app = create_app(args.vault or None)

    if args.headless:
        print(f"[Vault Desktop v1.0.0] Listening on {url}")
        uvicorn.run(app, host=args.host, port=port, log_level="warning")
        return

    srv = uvicorn.Server(uvicorn.Config(app, host=args.host, port=port, log_level="warning"))
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    wait_ready(url)

    try:
        import webview  # type: ignore
        webview.create_window("Vault", url, width=1260, height=820, min_size=(900, 620))
        webview.start()
        srv.should_exit = True
        return
    except Exception:
        pass

    print(f"[Vault Desktop v1.0.0] Opened desktop window at {url} (Press Ctrl+C to quit)")
    open_chromeless_app_window(url)
    try:
        while th.is_alive():
            time.sleep(0.5)
    except KeyboardInterrupt:
        srv.should_exit = True

if __name__ == "__main__":
    main()
