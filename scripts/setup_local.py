#!/usr/bin/env python3
"""ANSAPRA local bootstrap.

Verifies the environment instead of fabricating source files: a setup script
that invents `style.css` or `translations.json` silently masks a broken clone.

Usage:
    python scripts/setup_local.py            # check + prepare
    python scripts/setup_local.py --run      # check + prepare + launch
"""

from __future__ import annotations

import argparse
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUIRED_FILES = ["app.py", "requirements.txt", "data_manager.py",
                  "templates/index.html", "static/css/style.css"]
REQUIRED_MODULES = ["flask", "flask_cors", "requests", "werkzeug", "PyPDF2", "docx", "dotenv"]
MIN_PYTHON = (3, 10)


def log(msg: str) -> None:
    print(f"  {msg}")


def check_python() -> bool:
    if sys.version_info < MIN_PYTHON:
        log(f"FAIL Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+ required, found {sys.version.split()[0]}")
        return False
    log(f"OK   Python {sys.version.split()[0]}")
    return True


def check_structure() -> list[str]:
    missing = [f for f in REQUIRED_FILES if not (ROOT / f).exists()]
    for f in REQUIRED_FILES:
        log(("OK   " if (ROOT / f).exists() else "MISS ") + f)
    return missing


def check_modules() -> list[str]:
    missing = []
    for mod in REQUIRED_MODULES:
        try:
            __import__(mod)
            log(f"OK   {mod}")
        except ImportError:
            log(f"MISS {mod}")
            missing.append(mod)
    return missing


def install_requirements() -> None:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-r",
                           str(ROOT / "requirements.txt")])


def ensure_dirs() -> None:
    for d in ("data", "uploads"):
        (ROOT / d).mkdir(exist_ok=True)
        log(f"OK   {d}/")


def ensure_env() -> bool:
    env_path = ROOT / ".env"
    if env_path.exists():
        log("OK   .env present")
    else:
        template = ROOT / ".env.example"
        if not template.exists():
            log("MISS .env.example — create .env manually")
            return False
        body = template.read_text(encoding="utf-8")
        body = body.replace("SECRET_KEY=", f"SECRET_KEY={secrets.token_hex(32)}", 1)
        env_path.write_text(body, encoding="utf-8")
        log("NEW  .env created with a generated SECRET_KEY")
        log("ACTION add DEEPSEEK_API_KEY to .env before running")

    # Parse without leaking values
    for line in env_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("DEEPSEEK_API_KEY="):
            value = line.split("=", 1)[1].strip().strip('"').strip("'")
            if not value:
                log("WARN DEEPSEEK_API_KEY is empty — the interpretation endpoint will fail")
                return False
            os.environ["DEEPSEEK_API_KEY"] = value
            log("OK   DEEPSEEK_API_KEY loaded (value not printed)")
    return True


def check_import() -> bool:
    sys.path.insert(0, str(ROOT))
    try:
        from app import app  # noqa: F401
        log("OK   app imports cleanly")
        return True
    except Exception as exc:  # noqa: BLE001 - report, do not crash the bootstrap
        log(f"FAIL app import: {type(exc).__name__}: {exc}")
        return False


def run_server() -> None:
    sys.path.insert(0, str(ROOT))
    from app import app
    port = int(os.environ.get("PORT", 5000))
    print(f"\n  Serving on http://127.0.0.1:{port}  (Ctrl+C to stop)\n")
    app.run(host="127.0.0.1", port=port, debug=True, threaded=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare a local ANSAPRA instance")
    parser.add_argument("--run", action="store_true", help="launch the dev server after setup")
    parser.add_argument("--skip-install", action="store_true", help="do not pip install missing deps")
    args = parser.parse_args()

    print("ANSAPRA local bootstrap\n" + "=" * 44)
    if not check_python():
        return 1

    print("\n[1/5] Project structure")
    missing = check_structure()

    print("\n[2/5] Python dependencies")
    missing_mods = check_modules()
    if missing_mods and not args.skip_install:
        answer = input("Install missing dependencies now? (y/N): ").strip().lower()
        if answer == "y":
            install_requirements()
            missing_mods = check_modules()

    print("\n[3/5] Runtime directories")
    ensure_dirs()

    print("\n[4/5] Environment file")
    has_key = ensure_env()

    print("\n[5/5] Application import")
    imports = check_import() if not missing else False

    print("\n" + "=" * 44)
    blocking = []
    if missing:
        blocking.append("missing source files: " + ", ".join(missing))
    if missing_mods:
        blocking.append("missing modules: " + ", ".join(missing_mods))
    if not imports:
        blocking.append("app.py does not import")

    if blocking:
        print("NOT READY")
        for item in blocking:
            print(f"  - {item}")
        if "data_manager.py" in " ".join(blocking):
            print("\n  data_manager.py is the persistence layer and is not distributed")
            print("  with the public repository. Restore it from the maintainer's copy")
            print("  before running locally.")
        return 1

    print("READY" + ("" if has_key else " (interpretation disabled: no API key)"))
    if args.run:
        run_server()
    else:
        print("  Next: add DEEPSEEK_API_KEY to .env, then `python app.py`")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
