"""Prints the OpenAPI schema. Run with `python -m skarb.openapi`."""

import json

from skarb.main import create_app

if __name__ == "__main__":
    print(json.dumps(create_app().openapi(), indent=2))
