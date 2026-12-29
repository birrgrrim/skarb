"""Creates the key for off-site backups. Run with `python -m skarb.backup_key`.

Only the public half is saved, so a stolen machine or copy cannot open the backups.
"""

import sys

import pyrage

from skarb.config import Settings
from skarb.files import ensure_private_dir


def main() -> None:
    settings = Settings()
    path = settings.backup_key_path
    if path.exists():
        sys.exit(f"{path} already exists. Remove it first to start using a new key")
    ensure_private_dir(settings.data_dir)
    identity = pyrage.x25519.Identity.generate()
    print("Secret key. Save it in a password manager now: it is not stored and not shown again.")
    print(f"\n{identity}\n")
    path.write_text(f"{identity.to_public()}\n")
    print("New backups will be encrypted for this key.")


if __name__ == "__main__":
    main()
