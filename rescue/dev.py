"""Loopback-only demo with a disposable database and synthetic cases."""
import getpass
import os
import tempfile

import pgserver
import uvicorn
from pydantic import SecretStr

from .api import create_app
from .fake import LocalFake
from .migrate import migrate
from .service import Rescue


def demo():
    password = os.getenv("OPS_PASSWORD") or getpass.getpass("Choose a temporary desk password: ")
    if not password:
        raise SystemExit("A desk password is required")
    os.environ.update(OPS_USER="desk", OPS_PASSWORD=password, OPS_TENANT="alpha",
                      DEMO_ENABLED="true", EVAL_ENABLED="true", TMS_MODE="local-fake")
    for key in ("NDR_MODEL", "OPENAI_API_KEY", "POLL_LOCAL_TENANT"):
        os.environ.pop(key, None)
    server = pgserver.get_server(tempfile.mkdtemp(), cleanup_mode="delete")
    try:
        migrate(server.get_uri())
        service = Rescue(server.get_uri(), LocalFake(demo=True))
        for event in reversed(service.tms.events["alpha"]):
            service.start(event.awb, SecretStr("local-alpha"))
        uvicorn.run(create_app(service), host="127.0.0.1", port=3000, access_log=False)
    finally:
        server.cleanup()


if __name__ == "__main__":
    demo()
