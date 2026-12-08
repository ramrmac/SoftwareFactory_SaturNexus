"""Explicit CLI initializer for registering the default PI + Ollama local agent."""

from app.infrastructure.persistence.database import create_database
from app.modules.agent_manager.service import AgentManagerService


def main() -> None:
    """Idempotently register the initial PI + Ollama local agent after migrations."""
    database = create_database()
    try:
        agent = AgentManagerService().initialize_default_agent(database)
        print(agent.model_dump_json())
    finally:
        database.close()


if __name__ == "__main__":
    main()
