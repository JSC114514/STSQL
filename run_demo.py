#!/usr/bin/env python3
"""Install or verify a pinned SafeTraj-SQL dataset and serve the bundled workbench."""
import argparse
import errno
import os
from pathlib import Path
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
import zipfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts"))
from fetch_data import fetch, verify_installed
from safetraj.release_io import project_path, read_json


def prepare(options, config, data):
    current = data / "current"
    archive_name = config["archive_name"]
    if options.check_only:
        if options.bundle or options.download_url:
            raise ValueError("--check-only verifies the installed data; use --bundle or --download-url separately.")
        count, total = verify_installed(current, config)
        print(f"OK: {count} files, {total:,} bytes; all SHA-256 checks passed.")
        return

    bundle = options.bundle
    url = options.download_url or os.environ.get("SAFETRAJ_DATA_URL")
    if bundle is None and not url and os.environ.get("SAFETRAJ_DB"):
        return
    if bundle is None and not url and not current.exists() and (ROOT / archive_name).is_file():
        bundle = ROOT / archive_name
    if bundle is not None or url:
        print("Data:", fetch(data, config, bundle, download_url=url), flush=True)
    elif current.is_dir():
        verify_installed(current, config)
    else:
        raise ValueError(f"Place {archive_name} beside run_demo.py, or use --bundle PATH or --download-url URL.")


def announce(base_url, language, open_browser):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(300):
        try:
            with opener.open(base_url + "/api/meta", timeout=1) as response:
                if response.status == 200:
                    url = base_url + "/?lang=" + language
                    print("SafeTraj-SQL ready at " + url, flush=True)
                    if open_browser:
                        webbrowser.open(url)
                    return
        except OSError:
            time.sleep(0.2)


def serve(options):
    try:
        from uvicorn import Config, Server
    except ImportError as exc:
        raise ValueError("Install the demo dependencies: python -m pip install -r requirements-demo.txt") from exc
    if not 0 <= options.port <= 65535:
        raise ValueError("Port must be between 0 and 65535.")
    host = options.host
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as listener:
        if os.name == "nt":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        # Older quick launchers selected the next port when a service was already running.
        auto_port = options.next_port or options.legacy_language is not None
        last = min(options.port + (99 if auto_port else 0), 65535)
        for port in range(options.port, last + 1):
            try:
                listener.bind((host, port))
                break
            except OSError as exc:
                if port == last or exc.errno not in (errno.EADDRINUSE, 10048):
                    raise
        listener.listen(128)
        actual_port = listener.getsockname()[1]
        local_host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(host, host)
        if ":" in local_host:
            local_host = f"[{local_host}]"
        url = f"http://{local_host}:{actual_port}"
        language = options.lang or options.legacy_language or "zh"
        threading.Thread(target=announce, args=(url, language, options.open_browser), daemon=True).start()
        server = Server(Config("safetraj.api:app", host=host, port=actual_port, access_log=False))
        server.run(sockets=[listener])
        return 0 if server.started else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--bundle", "--local-zip", type=Path, metavar="ZIP", help="Install an offline release archive.")
    source.add_argument("--download-url", metavar="URL", help="Stream the release ZIP and verify its pinned SHA-256.")
    parser.add_argument("--check-only", action="store_true", help="Verify every installed file and exit.")
    parser.add_argument("--host", default=os.environ.get("SAFETRAJ_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=os.environ.get("PORT", "8000"))
    parser.add_argument("--lang", choices=("zh", "en"))
    parser.add_argument("legacy_language", choices=("zh", "en"), nargs="?", help=argparse.SUPPRESS)
    parser.add_argument("--next-port", action="store_true", help=argparse.SUPPRESS)
    browser = parser.add_mutually_exclusive_group()
    browser.add_argument("--open", dest="open_browser", action="store_true", help="Open the workbench in your browser.")
    browser.add_argument("--no-browser", dest="open_browser", action="store_false", help=argparse.SUPPRESS)
    parser.set_defaults(open_browser=False)
    options = parser.parse_args(argv)
    data = project_path("SAFETRAJ_DATA_DIR", "data")
    if options.check_only and not (data / "current").is_dir():
        raise ValueError("No installed data/current. Install the release ZIP with --bundle PATH first.")
    config = read_json(project_path("SAFETRAJ_RELEASE_CONFIG", "data_release.json"))
    prepare(options, config, data)
    if options.check_only:
        return 0
    return serve(options)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        sys.exit(f"Startup failed: {exc}")
