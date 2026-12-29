"""Sets the login password. Run with `python -m skarb.password`."""

import sys
from getpass import getpass

from sqlalchemy.orm import Session

from skarb.auth import set_password
from skarb.config import Settings
from skarb.database import create_db_engine
from skarb.errors import DomainError
from skarb.migrate import upgrade_database
from skarb.users import ensure_owner


def main() -> None:
    settings = Settings()
    password = getpass("New password: ")
    if getpass("Repeat it: ") != password:
        sys.exit("The passwords are different")
    upgrade_database(settings)
    engine = create_db_engine(settings.database_path)
    try:
        with Session(engine) as session, session.begin():
            set_password(session, ensure_owner(session), password)
    except DomainError as error:
        sys.exit(str(error))
    finally:
        engine.dispose()
    print("Password saved. Every device has to log in again.")


if __name__ == "__main__":
    main()
