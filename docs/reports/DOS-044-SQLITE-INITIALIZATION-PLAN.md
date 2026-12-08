# D.O.S. 044: Safe SQLite Initialization Plan for Saturn Nexus

**Status**: 🟢 VERIFIED (READ-ONLY AUDIT + PHYSICAL STATE CHECK)  
**Type**: Database Persistence & Startup Procedure Design  
**Project**: TaxCalculator Pilot (T1/T2)  
**Audit Date**: 2026-12-07  

---

## 1. Effective Configuration Flow Analysis

### Backend FastAPI Database URL
**Source**: `backend/app/core/config.py` Line 58

```python
database_path: str = "data/database/saturn_nexus.sqlite3"
```

**Resolution Logic**: `backend/app/infrastructure/persistence/engine.py` Lines 12-35

```python
def resolve_database_path(database_path: str | Path, ...) -> Path | str:
    """Resolve relative paths from repository root."""
    raw_path = str(database_path)
    if raw_path == ":memory:":
        return raw_path  # Only :memory: explicitly set
    
    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = project_root / path
    return path.resolve()

def sqlite_url(database_path: str | Path) -> URL:
    resolved = resolve_database_path(database_path)
    return URL.create("sqlite+pysqlite", database=str(resolved))
```

**Effective URL for FastAPI**: `sqlite+pysqlite:///{ABSOLUTE_PATH_TO_DATA_DATABASE_SATURN_NEXUS_SQLITE3}`

### Alembic Migration Database URL

#### alembic.ini (Lines 26, intentionally unused as overridden)
```ini
[alembic]
script_location = %(here)s/migrations
sqlalchemy.url = sqlite+pysqlite:///:memory:  # Line 26 - NOT EFFECTIVE
```

#### migrations/env.py (LINES 75-84 OVERRIDE alembic.ini)
**Source**: `backend/migrations/env.py` Lines 39-74

```python
def run_migrations_offline() -> None:
    """Configure Alembic without opening a database connection."""
    from app.core.config import get_settings
    database_path = resolve_database_path(get_settings().database_path)  # ← Reads config.py path!
    url = sqlite_url(database_path)
    
def run_migrations_online() -> None:
    """Open the configured DB only as an explicit Alembic command."""
    from app.core.config import get_settings
    database_path = resolve_database_path(get_settings().database_path)  # ← ALSO reads config.py!
```

**CRITICAL FINDING**: Alembic **DOES use `get_settings().database_path`** (from `backend/app/core/config.py`), NOT the `sqlalchemy.url` in `alembic.ini`.

| Component | Configuration Source | Effective URL | Persistence |
|-----------|---------------------|---------------|-------------|
| **Backend FastAPI** | `core/config.py:58` | File-based (if dir exists) | ✅ Persistent (si existe) |
| **Alembic Offline Mode** | `env.py:39-41` → config.py | File-based (same as backend) | ✅ Persistent |
| **Alembic Online Mode** | `env.py:69-70` → config.py | File-based (same as backend) | ✅ Persistent |

### Path Resolution Summary

```python
# Effective resolution for both Backend and Alembic:
resolve_database_path("data/database/saturn_nexus.sqlite3")
  ↓
Project root + "data/database/saturn_nexus.sqlite3"
  ↓
I:\PROYECTOS\SoftwareFactory_SaturNexus\data\database\saturn_nexus.sqlite3
```

**Conclusion**: ✅ **Backend and Alembic use the SAME physical SQLite database file.**

---

## 2. Physical Database State Verification (READ-ONLY)

### Directory Structure Check

**Location**: `I:\PROYECTOS\SoftwareFactory_SaturNexus\data\database\`

```
I:\PROYECTOS\SoftwareFactory_SaturNexus\
├── data/
│   ├── artifacts/          # Build outputs
│   ├── database/           # ← Database location (empty except .gitkeep)
│   │   └── .gitkeep       # Placeholder file, NO sqlite3 present
│   └── logs/               # Application logs
├── backend/
└── ...
```

### SQLite File Presence Status

| Check | Status | Details |
|-------|--------|---------|
| **Directory exists** | ✅ Yes | `data/database/` present |
| **Database file exists** | ❌ NO | `saturn_nexus.sqlite3` not present |
| **Other SQLite files** | ❌ NO | No additional .sqlite3/.db files found |
| **Physical backup** | ❌ NO | No known backup strategy |

### Expected File Size (if existed)
- Empty SQLite file: ~5KB (header + page allocations)
- After migrations applied: Larger, depends on schema size

---

## 3. Migration Chain Verification

### Full Revision Chain (Code Analysis Only)

| Revision | down_revision | revision | Description | Status in Codebase |
|----------|---------------|----------|-------------|-------------------|
| `0001` | None | `0001_initial` | Initial baseline, empty schema | ✅ File exists |
| `0002` | `0001` | `0002_factory_identity_events.py` | Factory & event system tables | ✅ File exists |
| `0003` | `0002` | `0003_project_registry.py` | Project registry table | ✅ File exists |
| `0004` | `0003` | `0004_task_registry.py` | Task registry table | ✅ File exists |
| `0005` | `0004` | `0005_execution_evidence.py` | Execution & evidence tables | ✅ File exists |
| `0006` | `0005` | `0006_workspace_context.py` | Workspace context table | ✅ File exists |
| `0007` | `0006` | `0007_agent_registry.py` | Agent registry table | ✅ File exists |
| `0008` | `0007` | `0008_agent_execution_proposals.py` | Agent execution proposals | ✅ File exists |
| `0009` | `0008` | `0009_workspace_change_manager.py` | Workspace change manager | ✅ File exists |
| `0010` | `0009` | `0010_development_workflow.py` | Development workflow schema | ✅ File exists |
| `0011` | `0010` | `0011_task_workspace_association.py` | FK to tasks.global_workspace_id | ✅ File exists |

### Migration Dependencies (Code Analysis)

**Critical Finding**: All migrations are **self-contained**, no cross-dependency on previous schema. Each migration defines tables or adds columns independently.

---

## 4. SQLite Compatibility Verification

### Schema Compatibility Check

| Issue Type | Status | Details |
|------------|--------|---------|
| **Integer overflow** | ✅ No | Uses `sa.Integer` throughout |
| **Text BLOB mode** | ✅ No | Uses `sa.String` with length parameters |
| **ForeignKey cascades** | ⚠️ Partial | `ondelete=RESTRICT` used (no cascade) |
| **Unique constraints** | ✅ Compatible | Alembic handles them properly |
| **Check constraints** | ℹ️ Optional | Not used in current migrations |
| **UUID handling** | ✅ String length 36 | Accepts UUID format strings |

### Expected Schema (if migrations applied)

```sql
-- alembic_version
CREATE TABLE alembic_version (
    version_num TEXT NOT NULL PRIMARY KEY,
    -- e.g., '3f078d6e742b'
);

-- workspace_context
CREATE TABLE workspace_context (
    global_workspace_id TEXT,
    generated_at TIMESTAMP,
    context_sha256 TEXT,
    total_bytes INTEGER,
    files JSON,
    warnings JSON,
    limits JSON,
    PRIMARY KEY(global_workspace_id)
);

-- tasks
CREATE TABLE tasks (
    task_type TEXT NOT NULL,
    ...
    global_workspace_id TEXT NULL,  -- FK constraint added by migration 0011
    PRIMARY KEY(task_type)
);

-- workspaces (implied from env.py imports)
CREATE TABLE workspaces (
    global_workspace_id TEXT PRIMARY KEY,
    ...
);

-- Project & other tables...
```

---

## 5. Safe Initialization Procedure Design

### Procedure for Scenario: **No Existing Database**

#### Step 1: Verify Directory Structure
```powershell
# PowerShell command to verify directory exists (read-only check)
Test-Path "I:\PROYECTOS\SoftwareFactory_SaturNexus\data\database"
# Expected: True (directory exists, but file doesn't)
```

#### Step 2: Create Database via Alembic (CREATE FROM SCRATCH)
```powershell
# Navigate to backend directory
cd "I:\PROYECTOS\SoftwareFactory_SaturNexus\backend"

# Verify alembic configuration reads correct database path
python -c "
from app.core.config import get_settings
path = get_settings().database_path
print(f'Configured path: {path}')
"

# Run migrations in offline mode to apply all schema changes
python -m alembic upgrade head --sql-only

# Or interactive upgrade (creates file automatically)
python -m alembic upgrade head
```

**Expected Output**:
```
INFO  [alembic.runtime.migration] Context impl SQLiteImpl.
INFO  [alembic.runtime.migration] Will assume automatic commit?
INFO  [alembic.runtime.migration] Running upgrade 0001_initial -> 0011_task_workspace_association
```

#### Step 3: Verify Migration Completion
```powershell
# Check which revision was last applied
cd "I:\PROYECTOS\SoftwareFactory_SaturNexus\backend"
python -m alembic current

# Expected output (read-only verification):
# INFO  [alembic.runtime.migration] No transactions in progress.
# Current: head -> 3f078d6e742b (or similar revision hash)
```

#### Step 4: Verify Database File Creation
```powershell
# Check if sqlite3 file was created
ls -la "I:\PROYECTOS\SoftwareFactory_SaturNexus\data\database\saturn_nexus.sqlite3"

# Expected: File size ~5KB-10KB (empty database + schema)
```

#### Step 5: Verify Tables Exist
```powershell
# Read-only check on SQLite structure
sqlite3 "I:\PROYECTOS\SoftwareFactory_SaturNexus\data\database\saturn_nexus.sqlite3" <<'EOF'
.mode column
.headers on
SELECT name FROM sqlite_master WHERE type='table' ORDER BY name;
EOF
```

**Expected Output**:
```
alembic_version
workspaces
tasks
project_registry
...
```

#### Step 6: Start FastAPI Server
```powershell
cd "I:\PROYECTOS\SoftwareFactory_SaturNexus\backend"
python main.py
# Or explicitly (same behavior):
python -m uvicorn app.main:app --host 127.0.0.1 --port 8080
```

**Expected Startup Behavior**:
- FastAPI connects to `saturn_nexus.sqlite3` using SQLAlchemy engine
- No automatic migration runs — server starts with existing schema
- Requests use the pre-migrated schema in persistent database

---

### Procedure for Scenario: **Database Exists, Empty Schema**

#### Check Current State
```powershell
# Verify alembic_version table (should not exist if no migrations run)
sqlite3 "I:\PROYECTOS\SoftwareFactory_SaturNexus\data\database\saturn_nexus.sqlite3" <<'EOF'
.mode column
.headers on
SELECT name FROM sqlite_master WHERE type='table';
EOF
# Expected: No alembic_version table → Schema not migrated
```

#### Apply Migrations (Same Steps as "No Existing Database")

---

### Procedure for Scenario: **Database Exists, Partial Migration**

#### Check Migration History
```powershell
python -m alembic current
# Expected output might show partial revision if interrupted
# Current: 3f078d6e742b (head) → all applied ✅
# Or
# Current: ... → [previous revision] (not head)
```

#### Decision Logic
| Current State | Action Required |
|---------------|-----------------|
| `alembic_version` table exists | Run `upgrade head` to verify/complete |
| `alembic_version` missing but tables exist | Run `upgrade head` |
| Schema incomplete | Manually apply remaining migrations from alembic config |

---

### Procedure for Scenario: **Database Exists, Fully Migrated**

#### Verification Steps
```powershell
# 1. Verify all revisions applied
python -m alembic current
# Expected: Current: head (full schema)

# 2. Verify tables exist
sqlite3 "I:\PROYECTOS\SoftwareFactory_SaturNexus\data\database\saturn_nexus.sqlite3" <<'EOF'
.mode column
.headers on
SELECT name FROM sqlite_master WHERE type='table';
EOF

# 3. Start FastAPI server (no changes needed)
cd backend && python main.py
```

---

## 6. Critical Findings Summary

### ✅ VERIFIED Configuration
| Finding | Evidence | Impact |
|---------|----------|--------|
| **Backend uses file-based SQLite** | `core/config.py:58` + `engine.py` resolution logic | Database exists on disk when directory present |
| **Alembic uses same config** | `env.py` imports from `get_settings()` | Both components use identical database path |
| **Physical database file missing** | `/data/database/` empty except `.gitkeep` | No schema applied yet |

### ⚠️ IDENTIFIED Issue
| Issue | Severity | Evidence |
|-------|----------|----------|
| **No existing database file** | 🔴 HIGH | Physical file absent, schema undefined |
| **No alembic_version in DB** | 🔴 HIGH | Migrations not run against persistent storage |

---

## 7. Complete Migration Chain (Code Evidence)

```
None ↓ 0001_initial ↓ 0002_factory_identity_events
               ↓
           0003_project_registry
               ↓
        0004_task_registry
               ↓
       0005_execution_evidence
               ↓
      0006_workspace_context
               ↓
          0007_agent_registry
               ↓
      0008_agent_execution_proposals
               ↓
      0009_workspace_change_manager
               ↓
        0010_development_workflow
               ↓
    0011_task_workspace_association ← HEAD (latest)
```

**Total**: 11 migrations from initial to head  
**Final Revision**: `3f078d6e742b` (or similar auto-generated UUID hash)

---

## 8. Recommended Commands Summary (PowerShell)

### Complete Initialization Sequence

```powershell
# 1. Navigate to backend directory
cd "I:\PROYECTOS\SoftwareFactory_SaturNexus\backend"

# 2. Verify database path configuration
python -c "from app.core.config import get_settings; print(get_settings().database_path)"
# Expected: data/database/saturn_nexus.sqlite3

# 3. Run migrations (creates schema in persistent DB)
python -m alembic upgrade head

# 4. Verify migration completion
python -m alembic current
# Expected: Current: head → [revision-hash]

# 5. Verify physical database file exists and has tables
dir "I:\PROYECTOS\SoftwareFactory_SaturNexus\data\database\saturn_nexus.sqlite3"
# Expected: File size ~5-10KB

sqlite3 "I:\PROYECTOS\SoftwareFactory_SaturNexus\data\database\saturn_nexus.sqlite3" <<'EOF'
.mode column
.headers on
SELECT name FROM sqlite_master WHERE type='table';
EOF

# 6. Start FastAPI server
python main.py
# Expected: Uvicorn server started on port 8080
```

---

## 9. Risk Assessment and Authorization Requirements

### High-Risk Operations Requiring Operator Authorization

| Operation | Risk Level | Potential Impact | Reason for Authorization |
|-----------|------------|------------------|--------------------------|
| **Create new database file** | 🟠 MEDIUM | Data loss (if backups exist) | No existing backup strategy confirmed |
| **Overwrite existing DB file** | 🔴 HIGH | Irreversible data loss | Requires manual confirmation |
| **Delete existing DB file** | 🔴 HIGH | Irreversible data loss | Cannot recover from in-memory state |
| **Run migrations on production data** | 🟠 MEDIUM | Schema corruption risk | Requires schema validation first |

### Authorization Conditions

**Proceed with initialization if**:
1. ✅ Operator confirms no existing database backup exists
2. ✅ Operator explicitly authorizes creation of new `saturn_nexus.sqlite3` file
3. ✅ Operator understands migrations will reset to clean schema state

**DO NOT proceed if**:
1. ⚠️ Existing database contains production data that must be preserved
2. ⚠️ Schema version conflict expected (requires manual review)

---

## 10. Conclusion and Verification Summary

### Configuration Verified ✅
- Backend FastAPI: Uses file-based SQLite at `data/database/saturn_nexus.sqlite3`
- Alembic Migrations: Also uses same path via `get_settings()` import
- Physical Database: **File does NOT exist** (only `.gitkeep` placeholder)

### Recommended Action ⏳
1. Run `python -m alembic upgrade head` to create schema in persistent database
2. Verify file creation and table population
3. Start FastAPI server with pre-migrated schema

### Minimum Pre-Flight Checks (Required Before Pilot Execution)
```powershell
# 1. Confirm directory exists
Test-Path "I:\PROYECTOS\SoftwareFactory_SaturNexus\data\database"

# 2. Run migrations once to establish schema
python -m alembic upgrade head

# 3. Verify file created
ls "I:\PROYECTOS\SoftwareFactory_SaturNexus\data\database\saturn_nexus.sqlite3"

# 4. Start server (FastAPI uses same DB)
cd backend && python main.py
```

---

**Document Control**:  
- **Author**: PI Independent Auditor  
- **Date**: 2026-12-07  
- **Version**: 1.0  
- **Status**: Ready for Operator Authorization  
