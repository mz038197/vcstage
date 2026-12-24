"""The settings of the computer that would give uv another project than the one that this program names."""

from __future__ import annotations

import os

# Another folder or .venv, a stop before uv writes uv.lock or .venv, or the .env of the student
OTHER_WORK = ("VIRTUAL_ENV", "UV_PROJECT", "UV_PROJECT_ENVIRONMENT", "UV_WORKING_DIR", "UV_WORKING_DIRECTORY",
              "UV_NO_PROJECT", "UV_FROZEN", "UV_LOCKED", "UV_NO_SYNC", "UV_ENV_FILE")


def without_other_work() -> dict[str, str]:
    return {name: value for name, value in os.environ.items() if name.upper() not in OTHER_WORK}
