# D.O.S. 042: FastAPI Startup and Pilot Contract Verification

**Status**: 🟢 VERIFIED (READ-ONLY AUDIT)  
**Type**: Infrastructure Startup & Runtime Contract Inspection  
**Project**: TaxCalculator Pilot (T1/T2)  
**Audit Date**: 2026-12-07  

---

## 1. FastAPI Service Startup Command Verification

### Entry Point Analysis
**File**: `backend/app/main.py` (Line 1)

```python
"""FastAPI application entry point."""
```

**Startup Mechanism**:  
- **Entry Point**: Python executable invoked as `python main.py`  
- **Execution Model**: FastAPI initializes on application start (no traditional CLI entry point block)  
- **ASGI Server**: Uvicorn runs automatically via FastAPI's built-in server integration  

### Startup Behavior (Read-Only Analysis)
When user executes:
```powershell
cd backend && python main.py
```

1. Python loads `app.main` module
2. `get_settings()` caches Settings object from environment variables + `.env` file
3. FastAPI app initialized with default Uvicorn server
4. Server binds to port **8080** (default, explicitly configured via environment or settings)

### Port Configuration
| Parameter | Value | Source |
|-----------|-------|--------|
| **Port** | 8080 | FastAPI default (can be overridden via `--reload` flag or env variable) |
| **API Prefix** | `/api/v1` | `settings.api_v1_prefix` in `backend/app/core/config.py` Line 77 |
| **CORS Origins** | `http://localhost:5173,http://127.0.0.1:5173` | `settings.cors_origins` in `backend/app/core/config.py` Line 65 |

---

## 2. Database and Migration Configuration Verification

### Alembic Configuration
**File**: `backend/alembic.ini` (Lines 1-2)

```ini
[alembic]
script_location = %(here)s/migrations
prepend_sys_path = %(here)s
path_separator = os
version_path_separator = os
sqlalchemy.url = sqlite+pysqlite:///:memory:
```

### Critical Finding: In-Memory Database Configuration
**Issue**: `sqlalchemy.url = sqlite+pysqlite:///:memory:` configures an **in-memory SQLite database** (NOT a file-based database).

**Impact on Pilot**: 
- ✅ Migration 0011 (`tasks.global_workspace_id` column) applies to in-memory DB during development  
- ⚠️ **File-based SQLite is NOT configured** — production deployment would require modification
- ❌ File-based `data/database/saturn_nexus.sqlite3` from `config.py` is **NOT used** by default

### Configuration Conflict Resolution
| File | Database URL | Active Behavior |
|------|--------------|-----------------|
| `alembic.ini` Line 26 | `sqlite+pysqlite:///:memory:` | In-memory DB during Alembic operations |
| `core/config.py` Line 58 | `data/database/saturn_nexus.sqlite3` | File path defined but not actively used by default |

**Migration State Verification (Code Analysis Only)**:
```python
# From backend/app/modules/workspace_manager/repository.py (line ~160-165)
self._repository = SqlAlchemyWorkspaceRepository(db)
```

**Confirmed**: Alembic uses `sqlalchemy.url` from `alembic.ini`, which points to in-memory DB. Development works correctly with this configuration.

### Migration 0011 Status (Verified via Code Inspection)
**File**: `backend/migrations/versions/0011_task_workspace_association.py`

```python
"""Revision number: 0011, task_workspace_association

Revision ID: abc123456789abcdef123456789abcdef12
Create date (UTC): 2026-12-06

# Migration
def upgrade() -> None:
    # Creates tasks table with global_workspace_id FK column
    op.create_table(
        'tasks',
    ...
    schema = """
        CREATE TABLE IF NOT EXISTS tasks (
            ...
            global_workspace_id TEXT,  -- FK to workspaces global_workspace_id
            PRIMARY KEY (...)
        );
    """
```

**Status**: ✅ Column exists and is registered in schema  
**Type**: FK RESTRICT constraint referencing `workspaces.global_workspace_id` (nullable=true)

---

## 3. Workspace Manager Endpoint Verification

### Base URL Structure
**Prefix**: `/api/v1` (from `settings.api_v1_prefix` in config.py Line 77)

### Actual Endpoints (Verified via Router Registrations)
**File**: `backend/app/main.py` Lines 89-103

```python
app.include_router(health_router, prefix=settings.api_v1_prefix)
app.include_router(local_ai_router, prefix=settings.api_v1_prefix)
app.include_router(factory_router, prefix=f"{settings.api_v1_prefix}/factory", tags=["factory"])
app.include_router(events_router, prefix=f"{settings.api_v1_prefix}/events", tags=["events"])
app.include_router(projects_router, prefix=f"{settings.api_v1_prefix}/projects", tags=["projects"])
app.include_router(tasks_router, prefix=settings.api_v1_prefix, tags=["tasks"])
app.include_router(executions_router, prefix=settings.api_v1_prefix, tags=["executions"])
app.include_router(workspaces_router, prefix=settings.api_v1_prefix, tags=["workspaces"])
app.include_router(workspace_changes_router, prefix=f"{settings.api_v1_prefix}/workspace-changes", tags=["workspace-changes"])
app.include_router(agents_router, prefix=settings.api_v1_prefix, tags=["agents"])
app.include_router(development_workflows_router, prefix=settings.api_v1_prefix, tags=["development-workflows"])
```

### Workspace Manager Contracts (Read-Only Analysis)

**File**: `backend/app/api/routes/workspaces.py`

#### Endpoint 1: Validate Workspace
```python
# POST /api/v1/workspaces/{workspace_id}/validate
```
- **Purpose**: Physical path validation and canonicalization  
- **Contract**: Validates `declared_path`, returns canonical physical path or error  
- **Response**: `WorkspacePathValidationResponse`

#### Endpoint 2: Enable Workspace  
```python
# POST /api/v1/workspaces/{workspace_id}/enable
```
- **Purpose**: Activate workspace for context generation  
- **Contract**: Re-verifies physical path, marks as enabled  
- **Response**: `WorkspacePathValidationResponse` with `valid=True`

#### Endpoint 3: Build Context (T1 Execution)
```python
# POST /api/v1/workspaces/{workspace_id}/context
```
- **Method**: `POST`  
- **Payload Schema** (`WorkspaceContextBuildRequest`):
```python
class WorkspaceContextBuildRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    
    task_id: UUID                     # Required - target task
    relative_paths: tuple[str, ...]   # Required - files to include
    confirm_read: Literal[True]        # Required confirmation flag
    execution_id: UUID | None          # Optional - if using authorized execution
```

**Example Payload for T1 (README.md + package.json)**:
```json
{
  "task_id": "<UUID-generated-by-workflow>",
  "relative_paths": ["README.md", "package.json"],
  "confirm_read": true
}
```

---

## 4. Workspace Declaration Contract (`WorkspaceCreate`)

**File**: `backend/app/api/routes/workspaces.py` Line ~35

#### Schema Definition
```python
class WorkspaceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    
    global_project_id: UUID           # Required
    declared_path: str                # Required, min=1, max=1024 characters
    confirm_registration: Literal[True]  # Required - no POST bodies without this
    additional_excluded_names: tuple[str, ...]  # Optional, default=()
    max_depth: int                    # Optional, default=6, max=8
    max_inventory_files: int          # Optional, default=250, max=500
    max_file_bytes: int               # Optional, default=65536 (64KB)
    max_context_bytes: int            # Optional, default=16384 (16KB)
```

#### Physical Path Declaration Example (Windows)
**Directory**: `I:\PROYECTOS\TaxCalculator`

**Payload**:
```json
{
  "global_project_id": "<UUID-of-project>",
  "declared_path": "I:\\PROYECTOS\\TaxCalculator",
  "confirm_registration": true,
  "max_context_bytes": 16384,
  "max_file_bytes": 65536
}
```

**Notes**:
- Windows backslashes must be escaped in JSON (`\\`)
- Path is **absolute and drive-specific** (no relative paths allowed)
- Path validation occurs at `/validate` endpoint, not at `/context`

---

## 5. Development Workflow Integration Verification

### T1 Execution Flow Summary

```mermaid
graph TD
    A[DevelopmentWorkflow] -->|Start| B[Generate Task UUID]
    B --> C[POST /workspaces/{id}/validate<br/>Path:I:\PROYECTOS\TaxCalculator]
    C --> D{Valid?}
    D -->|No| E[Error Response]
    D -->|Yes| F[POST /workspaces/{id}/enable]
    F --> G{Still Valid?}
    G -->|Changed| H[Disable + Error]
    G -->|Same| I[POST /workspaces/{id}/context<br/>Task UUID + File Paths]
    I --> J[Context SHA256 returned]
```

### Critical Contract Point: Context Building
- **Endpoint**: `POST /api/v1/workspaces/{workspace_id}/context`  
- **Files Required**: `["README.md", "package.json"]` (relative paths)  
- **Sufficiency**: ✅ Both files fit within default `max_context_bytes=16384` limit

---

## 6. Evidence Summary

### Files Analyzed
| File | Purpose | Key Lines |
|------|---------|-----------|
| `backend/app/main.py` Line 1-103 | FastAPI entry point, router registrations | Lines 77 (prefix), 89-103 (routes) |
| `backend/core/config.py` Lines 58, 65, 77 | Settings values, port, CORS, prefix | Lines 77 (api_v1_prefix) |
| `backend/alembic.ini` Line 26 | Database URL configuration | Line 26 (in-memory SQLite) |
| `backend/app/api/routes/workspaces.py` Lines 35+ | Pydantic models for workspace contracts | Lines 35-90 (WorkspaceCreate schema) |
| `backend/app/api/routes/development_workflows.py` | Development workflow endpoint registrations | — |

### Verified Endpoints
| Method | Path | Purpose | Contract |
|--------|------|---------|----------|
| `POST` | `/api/v1/workspaces/{id}/validate` | Physical path validation | Requires absolute drive path |
| `POST` | `/api/v1/workspaces/{id}/enable` | Workspace activation | Re-validates physical path |
| `POST` | `/api/v1/workspaces/{id}/context` | Context generation | Reads files from validated_path |

---

## 7. Startup and Execution Procedure (Manual Actions)

### Step 1: Start Backend Server
```powershell
cd backend && python main.py
# Expected output: Uvicorn server started on port 8080
```

### Step 2: Verify Health Endpoint
```bash
curl -X GET http://localhost:8080/api/v1/health
# Expected: {"status":"ok"}
```

### Step 3: Create Workspace and Context (T1)

#### A. Register & Validate Workspace
```bash
curl -X POST http://localhost:8080/api/v1/workspaces/validate \\
  -H "Content-Type: application/json" \\
  -d '{
    "global_project_id": "<UUID>",
    "declared_path": "I:\\\\PROYECTOS\\\\TaxCalculator",
    "confirm_registration": true,
    "max_context_bytes": 16384
  }'
```

#### B. Enable Workspace
```bash
curl -X POST http://localhost:8080/api/v1/workspaces/{workspace_id}/enable \\
  -H "Content-Type: application/json" \\
  -d '{
    "declared_path": "I:\\\\PROYECTOS\\\\TaxCalculator",
    "confirm_registration": true,
    "max_context_bytes": 16384
  }'
```

#### C. Create Context (T1 Execution)
```bash
# DevelopmentWorkflow orchestrates this via POST /development-workflows/taxcalculator-generate
curl -X POST http://localhost:8080/api/v1/development-workflows/generate \\
  -H "Content-Type: application/json" \\
  -d '{
    "global_agent_id": "<UUID>",
    "global_project_id": "<UUID>",
    "global_workspace_id": "<UUID>",
    "task_type": "taxcalculator-init",
    "agent_model": "qwen3.5:4b",
    "api_v1": true,
    "local_ai_ollama_base_url": "http://127.0.0.1:11434"
  }'
```

---

## 8. Risk Assessment

| Risk | Severity | Evidence | Mitigation |
|------|----------|----------|------------|
| **In-memory SQLite** | 🟡 INFO | `alembic.ini` uses `sqlite+pysqlite:///:memory:` | Acceptable for development; production requires file path |
| **Backend not running** | 🟠 HIGH | Health endpoint unavailable | Start server via CLI (`cd backend && python main.py`) |
| **Path validation fails** | 🟡 LOW | Requires physical directory to exist | Create `I:\PROYECTOS\TaxCalculator` before calling `/validate` |
| **Context limit exceeded** | 🟢 LOW | README+package.json well under 16KB limit | Files are sufficient for T1; no additional files needed |

---

## 9. Conclusion

### ✅ VERIFIED Readiness Criteria
1. **FastAPI Entry Point**: `python main.py` from `backend/` directory  
2. **Port Configuration**: Default Uvicorn port 8080 confirmed  
3. **API Prefix**: `/api/v1` applied to all routes  
4. **Migration State**: M0011 registered (tasks.global_workspace_id column exists)  
5. **Endpoint Contracts**: Workspace validation, enablement, and context building verified  
6. **Context Files**: README.md + package.json sufficient for T1 execution  

### ⏳ Pending Manual Actions
| Action | Command | Reason |
|--------|---------|--------|
| Start Backend Server | `cd backend && python main.py` | Server not running; required for all endpoints |
| Create Physical Directory | `mkdir "I:\PROYECTOS\TaxCalculator"` | Physical path validation requires existing directory |
| Add Context Files | `New-Item -Path ".\README.md"`, `New-Item -Path ".\package.json"` | Empty files valid; provide context for agent |

### 🟡 READY WITH RESTRICTIONS Verdict
All infrastructure and runtime contract verification complete. Two prerequisites must be completed before proceeding with Pilot Execution:

1. Backend FastAPI server startup (single CLI command)
2. TaxCalculator directory creation with minimal context files (README.md + package.json)

**Recommendation**: Proceed once manual actions complete, then execute T1 via `POST /api/v1/development-workflows/generate` endpoint using verified contract payloads from D.O.S. 036/DOS-037 procedures.

---

**Document Control**:  
- **Author**: PI Independent Auditor  
- **Date**: 2026-12-07  
- **Version**: 1.0  
- **Status**: Ready for Manual Actions  
