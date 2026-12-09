"""Open the SafeTraj-SQL workbench with a local or downloadable dataset."""
import argparse
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import shutil
import socket
import stat
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
from urllib.request import urlopen
import webbrowser
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parent
DATABASE = "safetraj.duckdb"


def unpack(bundle, destination):
    with ZipFile(bundle) as archive:
        for item in archive.infolist():
            name = item.filename
            path = PurePosixPath(name)
            kind = stat.S_IFMT(item.external_attr >> 16)
            if (not path.parts or path.is_absolute() or ".." in path.parts
                    or "\\" in name or ":" in name
                    or any(p.endswith((" ", ".")) or PureWindowsPath(p).is_reserved() for p in path.parts)
                    or kind not in (0, stat.S_IFDIR, stat.S_IFREG)):
                raise ValueError(f"Invalid bundle member: {name}")
            target = destination / path
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(item) as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
    if not (destination / DATABASE).is_file():
        raise ValueError(f"The bundle must contain {DATABASE} at its root.")


def prepare(bundle, url):
    data = ROOT / Path(os.environ.get("SAFETRAJ_DATA_DIR", "data")).expanduser()
    current = data / "current"
    catalog = ROOT / Path(os.environ.get("SAFETRAJ_DB", current / DATABASE)).expanduser()
    if catalog.is_file() and not (bundle or url):
        return
    if catalog != current / DATABASE:
        raise ValueError(f"To install a bundle, unset SAFETRAJ_DB and choose --data-dir. Configured database: {catalog}")
    if not bundle and not url:
        raise ValueError("Data missing. Run python run_demo.py --bundle safetraj-sql-demo-data-v3.zip")
    if not catalog.is_file() and (current.is_symlink() or (current.exists() and (not current.is_dir() or any(current.iterdir())))):
        raise ValueError(f"Data directory is occupied: {current}")

    data.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".install-", dir=data) as scratch:
        if url:
            if urlsplit(url).scheme not in ("https", "http"):
                raise ValueError("--download-url requires an HTTP or HTTPS URL.")
            bundle = Path(scratch) / "download.zip"
            print("Downloading the dataset…", flush=True)
            with urlopen(url, timeout=60) as src, bundle.open("wb") as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
        with ZipFile(bundle) as archive:
            report = json.loads(archive.read("build_report.json")) if "build_report.json" in archive.namelist() else {}

        def already_installed():
            if not catalog.is_file():
                return False
            installed = current / "build_report.json"
            if installed.is_file():
                previous = json.loads(installed.read_bytes()).get("database_sha256")
                if previous and previous == report.get("database_sha256"):
                    return True
            raise ValueError("A different dataset is already installed. Add --data-dir data-v3 to install this bundle separately.")

        if already_installed():
            return
        extracted = Path(scratch) / "dataset"
        extracted.mkdir()
        unpack(bundle, extracted)
        if already_installed():
            return
        try:
            # Windows requires an empty destination to be removed before rename.
            if current.is_dir() and not current.is_symlink():
                current.rmdir()
            extracted.rename(current)
        except OSError:
            if not already_installed():
                raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--bundle", type=Path, metavar="ZIP")
    source.add_argument("--download-url", metavar="URL")
    parser.add_argument("--host", default=os.environ.get("SAFETRAJ_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=os.environ.get("PORT", "8000"))
    parser.add_argument("--lang", choices=("en", "zh"), default="en", help="Interface language (default: en).")
    parser.add_argument("--data-dir", type=Path, help="Use a separate directory for data/current.")
    parser.add_argument("--open", action="store_true", help="Open the workbench in a browser.")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    if args.data_dir is not None:
        os.environ["SAFETRAJ_DATA_DIR"] = str(args.data_dir.expanduser().resolve())
    prepare(args.bundle, args.download_url)
    try:
        import uvicorn
    except ImportError:
        sys.exit("Install the demo dependencies with python -m pip install -r requirements-demo.txt")

    family = socket.AF_INET6 if ":" in args.host else socket.AF_INET
    with socket.create_server((args.host, args.port), family=family) as listener:
        port = listener.getsockname()[1]
        host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(args.host, args.host)
        url = f"http://{'[' + host + ']' if ':' in host else host}:{port}/?lang={args.lang}"
        server = uvicorn.Server(uvicorn.Config("safetraj.api:app", host=args.host, port=port))

        def announce():
            while not server.started:
                time.sleep(0.1)
            print(f"SafeTraj-SQL ready at {url}", flush=True)
            if args.open:
                webbrowser.open(url)

        threading.Thread(target=announce, daemon=True).start()
        server.run(sockets=[listener])
        return 0 if server.started else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, BadZipFile) as error:
        sys.exit(str(error))
