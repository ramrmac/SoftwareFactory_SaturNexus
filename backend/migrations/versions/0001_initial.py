"""Initial schema baseline; no business tables are defined in Foundation 1B."""

from typing import Sequence, Union

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Establish the Alembic revision baseline (Alembic owns its version table)."""
    pass


def downgrade() -> None:
    """Remove the baseline; Alembic removes its technical version table."""
    pass
