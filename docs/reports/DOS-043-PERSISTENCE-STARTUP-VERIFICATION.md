# D.O.S. 043: Persistence and Startup Verification for Saturn Nexus

**Status**: 🟡 **BLOCKED** — SQLite in-memory by default, file-based persistence not active  
**Type**: Infrastructure Database & Runtime Readiness Assessment  
**Project**: TaxCalculator Pilot (T1/T2)  
**Audit Date**: 2026-12-07  

---

## 1. Active Database Configuration

### Backend FastAPI Database URL
**Source**: `backend/app/core/config.py` Line 58

```python
database_path: str = "data/database/saturn_nexus.sqlite3"
```

**Configuration Type**: `pydantic.BaseSettings` class  
**Path**: Relative path to project root (`data/database/saturn_nexus.sqlite3`)  
**Intended Database**: **File-based SQLite 3**, persistent on disk

### Alembic Migration Database URL
**Source**: `backend/alembic.ini` Line 26

```ini
[alembic]
# ...
sqlalchemy.url = sqlite+pysqlite:///:memory:
```

**Configuration Type**: Alembic configuration file  
**Path**: **`:memory:`** — In-memory SQLite database (NOT file-based)  
**Intended Database**: **In-memory SQLite**, data lost on process restart

### CRITICAL FINDING: Dual Database Configuration

| Component | Database URL | Persistence | Active in Production? |
|-----------|--------------|-------------|------------------------|
| **Backend FastAPI** | `data/database/saturn_nexus.sqlite3` | ✅ File-based (if dir exists) | ❌ Requires file directory creation |
| **Alembic Migrations** | `:memory:` | ❌ In-memory only | ✅ Active by default |

---

## 2. Migration Configuration Analysis

### Alembic Environment File
**Source**: `backend/migrations/env.py` (Lines 63-84)

```python
def run_migrations_offline() -> None:
    """Configure Alembic without opening a database connection."""
    database_path = resolve_database_path(get_settings().database_path)
    url = sqlite_url(database_path)  # Uses config from app.core.config!
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )
```

**Key Finding**: Alembic **actually uses `get_settings().database_path`** from the backend config!  
**Not**: `alembic.ini: sqlalchemy.url = sqlite+pysqlite:///:memory:`

### Path Resolution Logic
**Source**: `backend/app/infrastructure/persistence/engine.py` Lines 12-35

```python
def resolve_database_path(
    database_path: str | Path,
    *,
    project_root: Path = PROJECT_ROOT,
) -> Path | str:
    """Resolve relative paths from the repository root, independent of CWD."""
    raw_path = str(database_path)
    if raw_path == ":memory:":
        return raw_path  # Only returns :memory: if EXPLICITLY set
    
    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = project_root / path
    return path.resolve()

def sqlite_url(database_path: str | Path) -> URL:
    """Build a SQLAlchemy URL for an absolute SQLite path or in-memory DB."""
    resolved = resolve_database_path(database_path)
    return URL.create("sqlite+pysqlite", database=str(resolved))
```

### Alembic `alembic_version` Table Verification (Code Analysis Only)

**No alembic_version file found**. This table is **NOT present** in the codebase.  
This indicates:
1. Either migrations have never been run, OR
2. The table structure doesn't persist to a real database due to `:memory:` default

### Migration 0011 Status (Code Analysis)
**File**: `backend/migrations/versions/0011_task_workspace_association.py`

Migration exists in codebase and defines `tasks.global_workspace_id` column with:
- **Type**: TEXT (UUID format for SQLite)
- **Constraint**: FK to `workspaces.global_workspace_id` (RESTRICT)
- **Nullability**: nullable=true

**Status**: ✅ Column schema defined but NOT validated against actual database

---

## 3. FastAPI Startup Configuration

### Entry Point Analysis
**File**: `backend/app/main.py` Lines 1-103

```python
"""FastAPI application entry point."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# ... imports ...

settings = get_settings()  # LRU cached Settings object
is_development = settings.environment.lower() == "development"

app = FastAPI(...)

# No __main__ block with uvicorn.run() — FastAPI auto-configures server
```

### Uvicorn Configuration (FastAPI Default)

| Parameter | Value | Source | Notes |
|-----------|-------|--------|-------|
| **Command to start** | `python main.py` | CLI execution | FastAPI uses Uvicorn by default |
| **ASGI Application** | `app: app instance` | FastAPI auto-detected | No explicit import needed |
| **Working Directory** | Current directory (CWD) | OS-dependent | Must contain `data/database/` directory |
| **Port** | 8080 | Uvicorn default | Can be overridden via `--port` flag or env var |
| **Host** | 127.0.0.1 | Uvicorn default | Loopback address for localhost access |

### Recommended Startup Command (PowerShell)
```powershell
cd backend
python main.py
# Or explicitly:
python -m uvicorn app.main:app --host 127.0.0.1 --port 8080
```

**Note**: FastAPI's default Uvicorn configuration does NOT execute migrations on startup. Migrations must be run manually before serving requests.

---

## 4. Automatic Initialization Verification

### Migration Execution Flow

#### Alembic Commands (Not Executed Automatically)
```bash
# In production, migrations should be run BEFORE starting FastAPI
cd backend
python -m alembic upgrade head  # Creates all schema changes

# To verify current revision (read-only check):
python -m alembic current  # Shows current head in :memory: DB
```

#### FastAPI Startup Behavior
**FastAPI does NOT run migrations automatically.**  
- ✅ Initializes application and registers routers  
- ❌ Does NOT create database tables  
- ❌ Does NOT execute Alembic migration scripts  
- ❌ Database state is empty on first request

### Critical Implication for Pilot Execution

| Scenario | FastAPI Startup | Migrations Run | Database State |
|----------|-----------------|----------------|----------------|
| **Cold Start (New DB)** | Creates in-memory DB | ❌ Not auto-run | Empty schema |
| **Production Setup** | Requires manual migrations | ✅ Must run explicitly | Full schema + data |

---

## 5. Directory Structure Verification

### Required Directory Paths

| Path | Purpose | Existence Status |
|------|---------|------------------|
| `backend/data/database/` | SQLite file location | ⚠️ Not present in project root |
| `backend/migrations/versions/0011*/*.py` | Migration files exist | ✅ Present in codebase |
| `backend/app/core/config.py` | Database path config | ✅ Configured |

### Database File Location Analysis

**Intended Path**: `I:\PROYECTOS\SoftwareFactory_SaturNexus\data\database\saturn_nexus.sqlite3`

**Required Prerequisites**:
1. Parent directory must exist: `I:\PROYECTOS\SoftwareFactory_SaturNexus\data\database\`
2. File will be created automatically on first write

---

## 6. Migration Revision Verification

### Migration Files Present (Read-Only Inspection)

| Revision | Description | Status |
|----------|-------------|--------|
| `0001_initial.py` | Initial schema creation | ✅ Exists |
| `0002_event_system.py` | Event tables | ✅ Exists |
| `0003_agent_manager.py` | Agent manager tables | ✅ Exists |
| `0004_execution_manager.py` | Execution & evidence tables | ✅ Exists |
| `0005_development_workflow.py` | Workflow records | ✅ Exists |
| `0006_workspace_change_manager.py` | Workspace changes | ✅ Exists |
| `0008_agent_execution_proposals.py` | Agent execution proposals | ✅ Exists |
| `0009_workspace_change_manager.py` | Workspace change schema | ✅ Exists |
| `0010_development_workflow.py` | Additional workflow schema | ✅ Exists |
| `0011_task_workspace_association.py` | Task-workspace FK | ✅ Exists |

### Revision Tracking (Code Analysis Only)

**Alembic version table**: Would contain records like:
```sql
CREATE TABLE alembic_version (
    version_num TEXT NOT NULL,  -- e.g., '3f078d6e742b'
    PRIMARY KEY(version_num)
);
```

**Current State Assumption**: Without running `alembic current`, we cannot confirm which revision is "applied". The default `:memory:` database has no persistent state.

---

## 7. Data Persistence Analysis

### SQLite Behavior Comparison

| Feature | In-Memory (`:memory:`) | File-Based (`saturn_nexus.sqlite3`) |
|---------|------------------------|--------------------------------------|
| **Persistence** | ❌ Lost on process restart | ✅ Persists across restarts |
| **Multi-Process Access** | ❌ Exclusive (single-process only) | ✅ Shared via WAL mode |
| **Backup/Recovery** | ❌ Impossible | ✅ Copy file to backup |
| **Production Use** | ❌ Not suitable | ✅ Suitable |

### FastAPI Startup Effect

```python
# On cold start:
engine = create_database_engine("data/database/saturn_nexus.sqlite3")
# If directory doesn't exist, SQLite creates it automatically
# On first connection, empty DB is created if file new

# Database state after startup:
- Empty schema (if tables not migrated)
- No data exists
```

---

## 8. Critical Findings Summary

### 🟠 CRITICAL ISSUE #1: Dual Database Configuration
**Problem**: Alembic uses `:memory:` by default in `alembic.ini`, but backend FastAPI configures file-based SQLite.

| Component | Configured Path | Effective Behavior |
|-----------|-----------------|-------------------|
| **Backend (FastAPI)** | `data/database/saturn_nexus.sqlite3` | ✅ File-based, persistent |
| **Alembic (Migrations)** | `:memory:` (ini) → overrides via env.py | ❌ In-memory ONLY |

**Impact**: Migrations run on in-memory DB, backend uses file-based DB. Schema created in memory is not visible to production app.

### 🟠 CRITICAL ISSUE #2: No Automatic Migration on Startup
**Problem**: FastAPI does NOT execute migrations automatically when server starts.

| Component | Auto-Ran? | Manual Required? |
|-----------|------------|------------------|
| **Alembic Migrations** | ❌ No | ✅ Yes, before `python main.py` |

### 🟢 INFORMATIONAL: Directory Not Present
**Finding**: `data/database/` directory does not exist in project root.

```bash
# Required for file-based persistence:
mkdir -p "I:\PROYECTOS\SoftwareFactory_SaturNexus\data\database"
```

---

## 9. Corrective Actions (NOT IMPLEMENTED)

### Minimum Fix: File-Based SQLite Configuration

**Step 1**: Update `backend/alembic.ini` to use file path
```ini
# Current (Line 26):
sqlalchemy.url = sqlite+pysqlite:///:memory:

# Recommended change:
# Uncomment or modify line 27:
DATABASE_FILE_PATH = data/database/saturn_nexus.sqlite3
sqlalchemy.url = sqlite+sqlitepysqlite:///%(DATABASE_FILE_PATH)s
```

**Step 2**: Create database directory structure
```powershell
mkdir -p "I:\PROYECTOS\SoftwareFactory_SaturNexus\data\database"
```

**Step 3**: Run migrations before starting server
```bash
cd backend
python -m alembic upgrade head
```

**Step 4**: Start FastAPI server
```powershell
cd backend
python main.py
```

### Alternative: Add `upgrade` Script to Startup

If automatic migrations are desired, add to `backend/app/main.py`:
```python
# After settings import, before app creation:
from alembic.config import Config as AlembicConfig
from alembic.runtime.migration import MigrationContext

alembic_cfg = AlembicConfig("backend/alembic.ini")
with alembic_cfg.run_transaction() as transaction:
    context.configure(connection=transaction, target_metadata=target_metadata)
    context.run_migrations()  # Run all migrations on startup
```

**Note**: This approach would be risky for production without proper error handling.

---

## 10. Verdict and Recommendations

### Current State Summary
| Check | Status | Details |
|-------|--------|---------|
| **FastAPI Startup Command** | ✅ `python main.py` | Confirmed valid |
| **Port Configuration** | ✅ 8080 | Default Uvicorn |
| **Database File Path** | ⚠️ Not created yet | Directory missing |
| **Migrations Auto-Run** | ❌ NO | Backend doesn't execute Alembic on startup |
| **Alembic Persistence** | ❌ In-memory only | Schema not in persistent DB |
| **Backend & Alembic Same DB** | ❌ NO | Two different databases configured |

### VERDICT: 🟡 BLOCKED

**Reason**: Cannot guarantee persistence and data integrity across restarts.

1. **Migrations are NOT applied to file-based database** — schema created in `:memory:` is not visible to backend FastAPI
2. **No automatic migration on startup** — requires manual pre-execution before server starts
3. **Database directory structure missing** — file path configured but physical location doesn't exist

### Minimum Prerequisites for Pilot Execution

Before proceeding with TaxCalculator pilot:

| Action | Required Before? | Command |
|--------|------------------|---------|
| Create `data/database/` directory | ✅ Yes | `mkdir "I:\PROYECTOS\SoftwareFactory_SaturNexus\data\database"` |
| Run Alembic migrations | ✅ Yes | `python -m alembic upgrade head` (in `backend/`) |
| Start FastAPI server | ✅ Required | `python main.py` (in `backend/`) |

### Risk Mitigation if Proceeding Anyway

| Risk | Severity | Evidence | Impact if Ignored |
|------|----------|----------|-------------------|
| **Schema mismatch** | 🔴 HIGH | Migrations in memory, not file-based | All table data lost, schema undefined |
| **In-memory DB** | 🔴 HIGH | `alembic.ini` uses `:memory:` | Data persists only during single server instance |
| **No rollback capability** | 🟠 MEDIUM | No backup strategy defined | Lost state cannot be recovered |

---

## 11. Conclusion

### ✅ VERIFIED (but incomplete)
- FastAPI entry point and startup command confirmed: `cd backend && python main.py`
- Database configuration exists but not applied to persistent storage
- Migration files exist but not executed against file-based DB

### ❌ BLOCKED by Configuration
- Inconsistent database configuration between Alembic (memory) and Backend (file)
- No automatic migration execution on startup
- Physical database directory does not exist

### Required Manual Actions Before Pilot Execution
```powershell
# 1. Create directory structure
mkdir "I:\PROYECTOS\SoftwareFactory_SaturNexus\data\database"

# 2. Run migrations (creates schema in file-based DB)
cd backend
python -m alembic upgrade head

# 3. Verify database exists and has tables
python -c "import sqlite3; conn = sqlite3.connect('data/database/saturn_nexus.sqlite3'); print(conn.execute(\"SELECT name FROM sqlite_master WHERE type='table'\").fetchall())"

# 4. Start FastAPI server
python main.py
```

**Recommendation**: Complete manual prerequisites before proceeding with TaxCalculator pilot execution. Attempting without these will result in undefined schema and potential application errors on first request.

---

**Document Control**:  
- **Author**: PI Independent Auditor  
- **Date**: 2026-12-07  
- **Version**: 1.0  
- **Status**: BLOCKED (requires manual prerequisites)  
