"""Run tests in isolated schemas of the dedicated local gfms_test database."""

import json
import os
import subprocess
import sys
from pathlib import Path


def main():
    credentials = json.loads(
        (Path(os.environ["LOCALAPPDATA"]) / "GFMS" / "postgres-credentials.json").read_text(
            encoding="utf-8"
        )
    )
    environment = os.environ.copy()
    environment["GFMS_TEST_POSTGRES_URL"] = (
        f"postgresql+psycopg://gfms:{credentials['app_password']}"
        f"@127.0.0.1:{credentials['port']}/gfms_test"
    )
    return subprocess.call([sys.executable, "-m", "pytest", "-q", *sys.argv[1:]], env=environment)


if __name__ == "__main__":
    raise SystemExit(main())
