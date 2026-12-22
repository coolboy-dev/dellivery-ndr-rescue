"""Loopback-only demo with a disposable database and synthetic cases."""
import argparse
import getpass
import os
import tempfile

import pgserver
import uvicorn
from dotenv import load_dotenv

from .api import create_app
from .fake import LocalFake
from .migrate import migrate
from .service import Rescue


def demo():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gemini", action="store_true", help="Send filtered terms to Gemini")
    args = parser.parse_args()
    password = os.getenv("OPS_PASSWORD") or getpass.getpass("Choose a temporary desk password: ")
    if not password:
        raise SystemExit("A desk password is required")
    os.environ.update(OPS_USER="desk", OPS_PASSWORD=password, OPS_TENANT="alpha",
                      DEMO_ENABLED="true", EVAL_ENABLED="true", TMS_MODE="local-fake")
    for key in ("NDR_MODEL", "OPENAI_API_KEY", "POLL_LOCAL_TENANT"):
        os.environ.pop(key, None)
    if args.gemini:
        load_dotenv(".env", interpolate=False)
        if not os.getenv("GEMINI_API_KEY", "").strip():
            raise SystemExit("Set GEMINI_API_KEY in .env first")
    else:
        os.environ.pop("GEMINI_API_KEY", None)
    server = pgserver.get_server(tempfile.mkdtemp(), cleanup_mode="delete")
    try:
        migrate(server.get_uri())
        service = Rescue(server.get_uri(), LocalFake(demo=True))
        service.poll_once("alpha")
        uvicorn.run(create_app(service), host="127.0.0.1", port=3000, access_log=False)
    finally:
        server.cleanup()


if __name__ == "__main__":
    demo()
