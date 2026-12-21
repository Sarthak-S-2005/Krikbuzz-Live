import argparse
from getpass import GetPassWarning, getpass
import warnings

from pydantic import ValidationError
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import DatabaseSettings
from app.core.database import database_engine
from app.models.user import Role
from app.schemas.auth import SignupInput
from app.services.accounts import DuplicateEmailError, create_account


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a new Krikbuzz Live administrator.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            password = getpass("Admin password: ")
            confirmation = getpass("Confirm admin password: ")
    except (EOFError, GetPassWarning):
        parser.exit(1, "Run this command in an interactive terminal with hidden input.\n")
    if password != confirmation:
        parser.exit(1, "Passwords do not match.\n")

    try:
        data = SignupInput(email=args.email, name=args.name, password=password)
        settings = DatabaseSettings()
    except ValidationError as exc:
        parser.exit(1, f"{exc.title}: {exc.error_count()} invalid field(s). Check the inputs and .env.\n")

    engine = database_engine(settings.database_url)
    try:
        with Session(engine) as session:
            create_account(session, data, Role.ADMIN)
    except DuplicateEmailError:
        parser.exit(1, "An account already uses this email. No roles were changed.\n")
    except OperationalError:
        parser.exit(1, "Database unavailable. Check DATABASE_URL and PostgreSQL.\n")
    finally:
        engine.dispose()

    print("Administrator created.")


if __name__ == "__main__":
    main()
