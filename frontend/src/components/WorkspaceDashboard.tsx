import { useEffect, useMemo, useState } from 'react'
import {
  createWorkspaceContext,
  disableWorkspace,
  enableWorkspace,
  getProjectTasks,
  getProjects,
  getTaskWorkspaceContexts,
  getWorkspaceContext,
  getWorkspaceInventory,
  getWorkspaces,
  registerWorkspace,
  validateWorkspace,
  type Project,
  type Task,
  type Workspace,
  type WorkspaceContext,
  type WorkspaceContextSummary,
  type WorkspaceInventory,
} from '../services/api'

const MAX_SELECTED_CONTEXT_FILES = 64

export function WorkspaceDashboard() {
  const [projects, setProjects] = useState<Project[]>([])
  const [projectId, setProjectId] = useState('')
  const [tasks, setTasks] = useState<Task[]>([])
  const [workspaces, setWorkspaces] = useState<Workspace[]>([])
  const [workspaceId, setWorkspaceId] = useState('')
  const [taskId, setTaskId] = useState('')
  const [workspacePath, setWorkspacePath] = useState('')
  const [inventory, setInventory] = useState<WorkspaceInventory | null>(null)
  const [selectedPaths, setSelectedPaths] = useState<string[]>([])
  const [executionId, setExecutionId] = useState('')
  const [context, setContext] = useState<WorkspaceContext | null>(null)
  const [contextHistory, setContextHistory] = useState<WorkspaceContextSummary[]>([])
  const [confirmRegistration, setConfirmRegistration] = useState(false)
  const [confirmRead, setConfirmRead] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const selectedWorkspace = workspaces.find((item) => item.global_workspace_id === workspaceId)
  const readyTasks = tasks.filter((task) => task.status === 'READY')
  const selectedBytes = useMemo(
    () =>
      selectedPaths.reduce(
        (total, path) => total + (inventory?.entries.find((entry) => entry.relative_path === path)?.size_bytes ?? 0),
        0,
      ),
    [inventory, selectedPaths],
  )

  useEffect(() => {
    let active = true
    getProjects()
      .then((response) => {
        if (!active) return
        setProjects(response.items)
        setProjectId((current) => current || response.items[0]?.global_project_id || '')
      })
      .catch((reason: unknown) => {
        if (active) setError(reason instanceof Error ? reason.message : 'No se pudieron cargar los proyectos.')
      })
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (!projectId) {
      setTasks([])
      setWorkspaces([])
      setWorkspaceId('')
      setTaskId('')
      return
    }
    let active = true
    Promise.all([getProjectTasks(projectId), getWorkspaces(projectId)])
      .then(([taskPage, workspacePage]) => {
        if (!active) return
        setTasks(taskPage.items)
        setTaskId((current) =>
          taskPage.items.some((task) => task.global_task_id === current && task.status === 'READY')
            ? current
            : taskPage.items.find((task) => task.status === 'READY')?.global_task_id || '',
        )
        setWorkspaces(workspacePage.items)
        setWorkspaceId((current) =>
          workspacePage.items.some((workspace) => workspace.global_workspace_id === current)
            ? current
            : workspacePage.items[0]?.global_workspace_id || '',
        )
        setInventory(null)
        setSelectedPaths([])
      })
      .catch((reason: unknown) => {
        if (active) setError(reason instanceof Error ? reason.message : 'No se cargó el espacio de trabajo.')
      })
    return () => {
      active = false
    }
  }, [projectId])

  useEffect(() => {
    if (!taskId) {
      setContextHistory([])
      return
    }
    let active = true
    getTaskWorkspaceContexts(taskId)
      .then((response) => {
        if (active) setContextHistory(response.items)
      })
      .catch((reason: unknown) => {
        if (active) setError(reason instanceof Error ? reason.message : 'No se cargó la evidencia de contexto.')
      })
    return () => {
      active = false
    }
  }, [taskId])

  async function perform(action: () => Promise<void>) {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await action()
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : 'La operación no pudo completarse.')
    } finally {
      setBusy(false)
    }
  }

  async function refreshWorkspaces(preferredWorkspaceId?: string) {
    if (!projectId) return
    const response = await getWorkspaces(projectId)
    setWorkspaces(response.items)
    setWorkspaceId((current) => {
      const preferred = preferredWorkspaceId || current
      return response.items.some((item) => item.global_workspace_id === preferred)
        ? preferred
        : response.items[0]?.global_workspace_id || ''
    })
  }

  async function refreshContextHistory() {
    if (!taskId) return
    const response = await getTaskWorkspaceContexts(taskId)
    setContextHistory(response.items)
  }

  function togglePath(path: string) {
    setSelectedPaths((current) =>
      current.includes(path) ? current.filter((item) => item !== path) : [...current, path],
    )
  }

  return (
    <section className="workspace-panel" aria-labelledby="workspace-title">
      <div className="section-heading">
        <div>
          <p className="eyebrow">FOUNDATION 1H · READ-ONLY</p>
          <h2 id="workspace-title">Workspace &amp; Context Manager</h2>
        </div>
        <p className="section-note">
          Solo se leen archivos locales que registres y selecciones explícitamente. No se ejecutan comandos ni se permite escritura.
        </p>
      </div>

      {error && <p className="notice notice--error" role="alert">{error}</p>}
      {notice && <p className="notice" role="status">{notice}</p>}

      <div className="workspace-grid">
        <section className="workspace-card">
          <h3>1. Proyecto y workspace</h3>
          <label className="field">
            Proyecto activo
            <select
              value={projectId}
              onChange={(event) => {
                setProjectId(event.target.value)
                setWorkspaceId('')
                setInventory(null)
                setContext(null)
              }}
              disabled={busy || projects.length === 0}
            >
              {projects.length === 0 && <option value="">No hay proyectos activos</option>}
              {projects.map((project) => (
                <option key={project.global_project_id} value={project.global_project_id}>
                  {project.name}
                </option>
              ))}
            </select>
          </label>

          <label className="field">
            Workspace registrado
            <select
              value={workspaceId}
              onChange={(event) => {
                setWorkspaceId(event.target.value)
                setInventory(null)
                setSelectedPaths([])
                setContext(null)
              }}
              disabled={busy || workspaces.length === 0}
            >
              {workspaces.length === 0 && <option value="">Registra una ruta abajo</option>}
              {workspaces.map((workspace) => (
                <option key={workspace.global_workspace_id} value={workspace.global_workspace_id}>
                  {workspace.declared_path} · {workspace.enabled ? 'ACTIVO' : workspace.validation_status}
                </option>
              ))}
            </select>
          </label>

          {selectedWorkspace && (
            <div className="workspace-actions">
              <span className={`state-pill ${selectedWorkspace.enabled ? 'state-pill--active' : ''}`}>
                {selectedWorkspace.enabled ? 'LECTURA HABILITADA' : selectedWorkspace.validation_status}
              </span>
              <div className="button-row">
                {!selectedWorkspace.enabled ? (
                  <>
                    <button
                      type="button"
                      className="button button--secondary"
                      disabled={busy}
                      onClick={() => void perform(async () => {
                        const result = await validateWorkspace(selectedWorkspace.global_workspace_id)
                        setNotice(result.message)
                        await refreshWorkspaces(selectedWorkspace.global_workspace_id)
                      })}
                    >
                      Validar ruta
                    </button>
                    <button
                      type="button"
                      className="button button--primary"
                      disabled={busy || selectedWorkspace.validation_status !== 'VALID'}
                      onClick={() => void perform(async () => {
                        const result = await enableWorkspace(selectedWorkspace.global_workspace_id)
                        setNotice(result.message)
                        await refreshWorkspaces(selectedWorkspace.global_workspace_id)
                      })}
                    >
                      Habilitar lectura
                    </button>
                  </>
                ) : (
                  <>
                    <button
                      type="button"
                      className="button button--secondary"
                      disabled={busy}
                      onClick={() => void perform(async () => {
                        setInventory(await getWorkspaceInventory(selectedWorkspace.global_workspace_id))
                        setSelectedPaths([])
                      })}
                    >
                      Inventariar archivos
                    </button>
                    <button
                      type="button"
                      className="button button--quiet"
                      disabled={busy}
                      onClick={() => void perform(async () => {
                        await disableWorkspace(selectedWorkspace.global_workspace_id)
                        setInventory(null)
                        setSelectedPaths([])
                        setNotice('Workspace deshabilitado.')
                        await refreshWorkspaces(selectedWorkspace.global_workspace_id)
                      })}
                    >
                      Deshabilitar
                    </button>
                  </>
                )}
              </div>
            </div>
          )}

          <div className="register-form">
            <label className="field">
              Ruta absoluta local
              <input
                value={workspacePath}
                onChange={(event) => setWorkspacePath(event.target.value)}
                placeholder="C:\proyectos\mi-proyecto"
                maxLength={1024}
                disabled={busy || !projectId}
              />
            </label>
            <label className="check-field">
              <input
                type="checkbox"
                checked={confirmRegistration}
                onChange={(event) => setConfirmRegistration(event.target.checked)}
                disabled={busy}
              />
              Confirmo registrar esta ruta local para el proyecto seleccionado.
            </label>
            <button
              type="button"
              className="button button--primary"
              disabled={busy || !projectId || !workspacePath.trim() || !confirmRegistration}
              onClick={() => void perform(async () => {
                const created = await registerWorkspace(projectId, workspacePath.trim())
                setWorkspacePath('')
                setConfirmRegistration(false)
                setNotice('Workspace registrado. Valida la ruta y habilita la lectura por separado.')
                await refreshWorkspaces(created.global_workspace_id)
              })}
            >
              Registrar workspace
            </button>
          </div>
        </section>

        <section className="workspace-card">
          <h3>2. Archivos y contexto</h3>
          {!selectedWorkspace?.enabled && (
            <p className="muted-copy">Habilita un workspace para consultar su inventario.</p>
          )}
          {selectedWorkspace?.enabled && !inventory && (
            <p className="muted-copy">Solicita un inventario explícito para elegir archivos de texto.</p>
          )}
          {inventory && (
            <>
              <div className="inventory-meta">
                <span>{inventory.entries.length} archivos elegibles</span>
                <span>Límite por contexto: {formatBytes(inventory.limits.max_context_bytes)}</span>
              </div>
              {inventory.warnings.map((warning) => (
                <p className="inline-warning" key={warning}>{warning}</p>
              ))}
              <div className="file-list" aria-label="Archivos de texto elegibles">
                {inventory.entries.length === 0 && <p className="muted-copy">No se encontraron archivos elegibles.</p>}
                {inventory.entries.map((entry) => (
                  <label className="file-row" key={entry.relative_path}>
                    <input
                      type="checkbox"
                      checked={selectedPaths.includes(entry.relative_path)}
                      onChange={() => togglePath(entry.relative_path)}
                      disabled={busy}
                    />
                    <span className="file-name">{entry.relative_path}</span>
                    <span className="file-size">{formatBytes(entry.size_bytes)}</span>
                  </label>
                ))}
              </div>
              {inventory.excluded.length > 0 && (
                <details className="excluded-list">
                  <summary>{inventory.excluded.length} elementos excluidos por política</summary>
                  {inventory.excluded.slice(0, 100).map((entry) => (
                    <div className="excluded-row" key={`${entry.relative_path}:${entry.reason}`}>
                      <span>{entry.relative_path}</span><span>{entry.reason}</span>
                    </div>
                  ))}
                </details>
              )}
              {inventory.truncated && <p className="inline-warning">Inventario truncado por sus límites configurados.</p>}
            </>
          )}
          <label className="field">
            Tarea en estado READY
            <select
              value={taskId}
              onChange={(event) => {
                setTaskId(event.target.value)
                setContext(null)
              }}
              disabled={busy || readyTasks.length === 0}
            >
              {readyTasks.length === 0 && <option value="">No hay tareas READY</option>}
              {readyTasks.map((task) => (
                <option key={task.global_task_id} value={task.global_task_id}>
                  {task.title}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            Execution ID autorizado (opcional)
            <input
              value={executionId}
              onChange={(event) => setExecutionId(event.target.value.trim())}
              placeholder="UUID de una autorización activa para esta tarea"
              disabled={busy}
            />
          </label>
          <p className="muted-copy">
            Si se indica un Execution ID, la API verifica que esté autorizado, vigente y ligado a esta tarea. Para usarlo en una inferencia, incluye el ID del contexto en la solicitud de ejecución.
          </p>
          <label className="check-field">
            <input
              type="checkbox"
              checked={confirmRead}
              onChange={(event) => setConfirmRead(event.target.checked)}
              disabled={busy}
            />
            Confirmo leer los archivos seleccionados y guardarlos como evidencia de contexto.
          </label>
          {selectedBytes > (selectedWorkspace?.max_context_bytes ?? 0) && (
            <p className="inline-warning">La selección supera el límite total de contexto.</p>
          )}
          {selectedPaths.length > MAX_SELECTED_CONTEXT_FILES && (
            <p className="inline-warning">Selecciona como máximo {MAX_SELECTED_CONTEXT_FILES} archivos por contexto.</p>
          )}
          <button
            type="button"
            className="button button--primary"
            disabled={
              busy
              || !selectedWorkspace?.enabled
              || !taskId
              || selectedPaths.length === 0
              || selectedPaths.length > MAX_SELECTED_CONTEXT_FILES
              || !confirmRead
              || selectedBytes > (selectedWorkspace?.max_context_bytes ?? 0)
            }
            onClick={() => void perform(async () => {
              if (!selectedWorkspace) throw new Error('Selecciona un workspace habilitado.')
              const created = await createWorkspaceContext(
                selectedWorkspace.global_workspace_id,
                taskId,
                selectedPaths,
                executionId || null,
              )
              setContext(created)
              setConfirmRead(false)
              setNotice(`Contexto guardado. SHA-256: ${created.context_sha256}`)
              await refreshContextHistory()
            })}
          >
            Leer selección y guardar contexto
          </button>
        </section>
      </div>

      <section className="evidence-card" aria-labelledby="evidence-title">
        <div className="evidence-heading">
          <div>
            <h3 id="evidence-title">Contexto y evidencia</h3>
            <p className="muted-copy">Cada contexto conserva la selección, los hashes y el vínculo de tarea/ejecución; el contenido solo se muestra al abrir una evidencia.</p>
          </div>
          {context && <span className="state-pill state-pill--active">EVIDENCIA VERIFICADA</span>}
        </div>
        {context && <ContextDetails context={context} />}
        {contextHistory.length > 0 && (
          <div className="context-history">
            <h4>Contextos recientes de la tarea</h4>
            {contextHistory.map((item) => (
              <button
                type="button"
                className="context-history-row"
                key={item.global_context_id}
                disabled={busy}
                onClick={() => void perform(async () => {
                  setContext(await getWorkspaceContext(item.global_context_id))
                })}
              >
                <span>{item.generated_at.replace('T', ' ').slice(0, 19)} · {item.files.length} archivo(s)</span>
                <code>{item.context_sha256}</code>
              </button>
            ))}
          </div>
        )}
        {contextHistory.length === 0 && !context && (
          <p className="muted-copy">Aún no hay evidencia de contexto para esta tarea.</p>
        )}
      </section>
    </section>
  )
}

function ContextDetails({ context }: { context: WorkspaceContext }) {
  return (
    <div className="context-result">
      <dl className="context-facts">
        <div><dt>Context ID</dt><dd><code>{context.global_context_id}</code></dd></div>
        <div><dt>Task ID</dt><dd><code>{context.global_task_id}</code></dd></div>
        <div><dt>Execution ID</dt><dd><code>{context.global_execution_id ?? 'No vinculado'}</code></dd></div>
        <div><dt>SHA-256</dt><dd><code>{context.context_sha256}</code></dd></div>
        <div><dt>Tamaño</dt><dd>{formatBytes(context.total_bytes)}</dd></div>
      </dl>
      {context.warnings.map((warning) => <p className="inline-warning" key={warning}>{warning}</p>)}
      {context.files.map((file) => (
        <details className="context-file" key={file.relative_path}>
          <summary>{file.relative_path} · {formatBytes(file.size_bytes)} · SHA-256 {file.sha256}</summary>
          <pre>{file.content}</pre>
        </details>
      ))}
    </div>
  )
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  return `${(bytes / 1024).toFixed(1)} KB`
}
