"""Explicit command-line initializer for this factory installation."""

from app.infrastructure.persistence.database import create_database
from app.modules.factory_identity.service import FactoryIdentityService


def main() -> None:
    """Create/read the installation identity after Alembic migrations are applied."""
    database = create_database()
    try:
        identity = FactoryIdentityService().initialize(database)
        print(identity.model_dump_json())
    finally:
        database.close()


if __name__ == "__main__":
    main()
