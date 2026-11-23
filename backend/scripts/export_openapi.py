"""Print the OpenAPI schema as JSON (consumed by the frontend's typed client generator).

    uv run python -m scripts.export_openapi > openapi.json

Builds the app with a throwaway signing key so nothing is written to the data dir and no database
connection is made (the lifespan doesn't run).
"""

import json
import sys

from pydantic import SecretStr

from app.core.config import Settings
from app.main import create_app


def main() -> None:
    settings = Settings(secret_key=SecretStr("openapi-export-" + "x" * 32), log_level="ERROR")
    schema = create_app(settings).openapi()
    json.dump(schema, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
