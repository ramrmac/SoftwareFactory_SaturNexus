"""Alembic environment bound to the configured project-local SQLite database."""

from logging.config import fileConfig
from pathlib import Path
import sys

from alembic import context
from sqlalchemy.engine import Connection

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.infrastructure.persistence.base import Base  # noqa: E402
from app.infrastructure.persistence.engine import (  # noqa: E402
    create_database_engine,
    resolve_database_path,
    sqlite_url,
)
from app.modules.event_system.models import EventRecord  # noqa: E402,F401
from app.modules.execution_manager.models import (  # noqa: E402,F401
    ExecutionRecord,
    EvidenceRecord,
    ReviewRecord,
)
from app.modules.factory_identity.models import FactoryIdentityRecord  # noqa: E402,F401
from app.modules.project_manager.models import ProjectRecord  # noqa: E402,F401
from app.modules.task_manager.models import TaskRecord  # noqa: E402,F401
from app.modules.workspace_manager.models import (  # noqa: E402,F401
    WorkspaceContextRecord,
    WorkspaceRecord,
)
from app.modules.agent_manager.models import (  # noqa: E402,F401
    AgentCapabilityRecord,
    AgentProfileRecord,
    AgentRecord,
    AgentProposalRecord,
)
from app.modules.workspace_change_manager.models import (  # noqa: E402,F401
    WorkspaceChangeOperationRecord,
    WorkspaceChangeProposalRecord,
    WorkspaceChangeReviewRecord,
)
from app.modules.development_workflow.models import DevelopmentWorkflowRecord  # noqa: E402,F401

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Configure Alembic without opening a database connection."""
    database_path = resolve_database_path(get_settings().database_path)
    url = sqlite_url(database_path)
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Open the configured DB only as an explicit Alembic command."""
    database_path = resolve_database_path(get_settings().database_path)
    if database_path != ":memory:":
        assert isinstance(database_path, Path)
        database_path.parent.mkdir(parents=True, exist_ok=True)

    engine = create_database_engine(database_path)
    try:
        with engine.connect() as connection:
            _run_with_connection(connection)
    finally:
        engine.dispose()


def _run_with_connection(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
