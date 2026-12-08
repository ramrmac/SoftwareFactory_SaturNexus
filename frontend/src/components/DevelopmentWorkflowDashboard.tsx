import { useEffect, useState } from 'react'
import {
  applyChangeProposal,
  cancelDevelopmentWorkflow,
  getChangeProposal,
  getChangeProposalDiff,
  getProjects,
  getProjectTasks,
  getWorkspaces,
  listProjectDevelopmentWorkflows,
  reviewChangeProposal,
  startDevelopmentWorkflow,
  type ChangeReviewDecision,
  type DevelopmentWorkflow,
  type Project,
  type Task,
  type Workspace,
  type WorkspaceChangeDiff,
  type WorkspaceChangeProposal,
} from '../services/api'

export function DevelopmentWorkflowDashboard() {
  const [projects, setProjects] = useState<Project[]>([])
  const [projectId, setProjectId] = useState('')
  const [tasks, setTasks] = useState<Task[]>([])
  const [taskId, setTaskId] = useState('')
  const [workspaces, setWorkspaces] = useState<Workspace[]>([])
  const [workspaceId, setWorkspaceId] = useState('')
  const [contextPathsText, setContextPathsText] = useState('README.md')
  const [operatorLabel, setOperatorLabel] = useState('operator')

  const [workflows, setWorkflows] = useState<DevelopmentWorkflow[]>([])
  const [selectedWorkflowId, setSelectedWorkflowId] = useState('')
  const [linkedProposal, setLinkedProposal] = useState<WorkspaceChangeProposal | null>(null)
  const [linkedDiff, setLinkedDiff] = useState<WorkspaceChangeDiff | null>(null)

  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const readyTasks = tasks.filter((item) => item.status === 'READY')
  const enabledWorkspaces = workspaces.filter((item) => item.enabled)
  const selectedWorkflow =
    workflows.find((item) => item.global_workflow_id === selectedWorkflowId) ?? null

  useEffect(() => {
    let active = true
    getProjects()
      .then((page) => {
        if (!active) return
        setProjects(page.items)
        setProjectId((current) => current || page.items[0]?.global_project_id || '')
      })
      .catch((reason: unknown) => {
        if (active) {
          setError(reason instanceof Error ? reason.message : 'No se pudieron cargar los proyectos.')
        }
      })
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (!projectId) {
      setTasks([])
      setWorkspaces([])
      setWorkflows([])
      return
    }
    let active = true
    Promise.all([
      getProjectTasks(projectId),
      getWorkspaces(projectId),
      listProjectDevelopmentWorkflows(projectId),
    ])
      .then(([taskPage, wsPage, wfPage]) => {
        if (!active) return
        setTasks(taskPage.items)
        setWorkspaces(wsPage.items)
        setWorkflows(wfPage.items)
        const firstReady = taskPage.items.find((t) => t.status === 'READY')
        setTaskId((cur) =>
          taskPage.items.some((t) => t.global_task_id === cur && t.status === 'READY')
            ? cur
            : firstReady?.global_task_id || '',
        )
        const firstEnabled = wsPage.items.find((w) => w.enabled)
        setWorkspaceId((cur) =>
          wsPage.items.some((w) => w.global_workspace_id === cur && w.enabled)
            ? cur
            : firstEnabled?.global_workspace_id || '',
        )
        setSelectedWorkflowId((cur) =>
          wfPage.items.some((w) => w.global_workflow_id === cur)
            ? cur
            : wfPage.items[0]?.global_workflow_id || '',
        )
      })
      .catch((reason: unknown) => {
        if (active) {
          setError(reason instanceof Error ? reason.message : 'No se pudieron cargar datos del proyecto.')
        }
      })
    return () => {
      active = false
    }
  }, [projectId])

  useEffect(() => {
    const changeId = selectedWorkflow?.global_change_id
    if (!changeId) {
      setLinkedProposal(null)
      setLinkedDiff(null)
      return
    }
    let active = true
    Promise.all([getChangeProposal(changeId), getChangeProposalDiff(changeId)])
      .then(([proposal, diff]) => {
        if (!active) return
        setLinkedProposal(proposal)
        setLinkedDiff(diff)
      })
      .catch(() => {
        if (active) {
          setLinkedProposal(null)
          setLinkedDiff(null)
        }
      })
    return () => {
      active = false
    }
  }, [selectedWorkflow?.global_change_id, selectedWorkflow?.status])

  async function refreshProjectWorkflows(preferredId?: string) {
    if (!projectId) return
    const wfPage = await listProjectDevelopmentWorkflows(projectId)
    setWorkflows(wfPage.items)
    const target = preferredId || selectedWorkflowId
    setSelectedWorkflowId(
      wfPage.items.some((w) => w.global_workflow_id === target)
        ? target
        : wfPage.items[0]?.global_workflow_id || '',
    )
  }

  async function handleStartWorkflow() {
    const paths = contextPathsText
      .split(',')
      .map((item) => item.trim())
      .filter(Boolean)
    if (!taskId || !workspaceId || paths.length === 0) return

    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const created = await startDevelopmentWorkflow({
        global_task_id: taskId,
        global_workspace_id: workspaceId,
        context_relative_paths: paths,
        operator_label: operatorLabel,
      })
      await refreshProjectWorkflows(created.global_workflow_id)
      setNotice(
        `Workflow ${created.status} generado con propuesta en Workspace Change Manager (sin modificar archivos).`,
      )
    } catch (reason: unknown) {
      await refreshProjectWorkflows().catch(() => undefined)
      setError(reason instanceof Error ? reason.message : 'No se pudo ejecutar el workflow.')
    } finally {
      setBusy(false)
    }
  }

  async function handleReviewLinked(decision: ChangeReviewDecision) {
    if (!linkedProposal) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const updated = await reviewChangeProposal(linkedProposal.global_change_id, {
        decision,
        reviewer_label: operatorLabel,
        reviewed_proposal_sha256: linkedProposal.proposal_sha256,
        note: 'Revisado desde Agent Development Workflow',
      })
      setLinkedProposal(updated)
      await refreshProjectWorkflows(selectedWorkflowId)
      setNotice(`Propuesta marcada como ${updated.status}.`)
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : 'No se pudo revisar la propuesta.')
    } finally {
      setBusy(false)
    }
  }

  async function handleApplyLinked() {
    if (!linkedProposal) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const updated = await applyChangeProposal(
        linkedProposal.global_change_id,
        linkedProposal.proposal_sha256,
      )
      setLinkedProposal(updated)
      await refreshProjectWorkflows(selectedWorkflowId)
      setNotice(`Propuesta aplicada mediante Workspace Change Manager (${updated.status}).`)
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : 'Error al aplicar la propuesta.')
    } finally {
      setBusy(false)
    }
  }

  async function handleCancelWorkflow() {
    if (!selectedWorkflow) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await cancelDevelopmentWorkflow(
        selectedWorkflow.global_workflow_id,
        'Cancelado por el operador desde el dashboard',
      )
      await refreshProjectWorkflows(selectedWorkflow.global_workflow_id)
      setNotice('Workflow cancelado.')
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : 'No se pudo cancelar el workflow.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="workspace-panel" aria-labelledby="dev-workflow-title">
      <div className="panel-header">
        <div>
          <p className="eyebrow">FOUNDATION 1K · AGENT DEVELOPMENT WORKFLOW</p>
          <h2 id="dev-workflow-title">Flujo de desarrollo asistido por IA local</h2>
          <p className="muted">
            El agente propone mediante PI + Ollama; el sistema valida; el operador aprueba y
            Workspace Change Manager aplica.
          </p>
        </div>
      </div>

      {error && (
        <p className="feedback error" role="alert">
          {error}
        </p>
      )}
      {notice && (
        <p className="feedback notice" role="status">
          {notice}
        </p>
      )}

      <div className="workspace-grid">
        <div className="card">
          <h3>Iniciar workflow sobre tarea READY</h3>
          <div className="field-row">
            <label>
              Proyecto
              <select value={projectId} onChange={(e) => setProjectId(e.target.value)}>
                {projects.map((p) => (
                  <option key={p.global_project_id} value={p.global_project_id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Tarea READY
              <select value={taskId} onChange={(e) => setTaskId(e.target.value)}>
                {readyTasks.map((t) => (
                  <option key={t.global_task_id} value={t.global_task_id}>
                    {t.title}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="field-row">
            <label>
              Workspace habilitado
              <select value={workspaceId} onChange={(e) => setWorkspaceId(e.target.value)}>
                {enabledWorkspaces.map((w) => (
                  <option key={w.global_workspace_id} value={w.global_workspace_id}>
                    {w.declared_path}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Operador
              <input
                type="text"
                value={operatorLabel}
                onChange={(e) => setOperatorLabel(e.target.value)}
              />
            </label>
          </div>
          <label>
            Archivos de contexto (rutas relativas separadas por coma)
            <input
              type="text"
              value={contextPathsText}
              onChange={(e) => setContextPathsText(e.target.value)}
              placeholder="README.md, app/main.py"
            />
          </label>
          <div className="actions">
            <button
              type="button"
              disabled={busy || !taskId || !workspaceId || !operatorLabel.trim()}
              onClick={() => void handleStartWorkflow()}
            >
              Ejecutar workflow asistido
            </button>
          </div>
        </div>

        <div className="card">
          <h3>Workflows del proyecto</h3>
          {workflows.length === 0 ? (
            <p className="muted">No hay workflows registrados para este proyecto.</p>
          ) : (
            <ul className="workspace-list">
              {workflows.map((wf) => (
                <li
                  key={wf.global_workflow_id}
                  className={wf.global_workflow_id === selectedWorkflowId ? 'selected' : ''}
                >
                  <button
                    type="button"
                    className="list-select"
                    onClick={() => setSelectedWorkflowId(wf.global_workflow_id)}
                  >
                    <strong>{wf.status}</strong>
                    <span>
                      Tarea: {wf.global_task_id.slice(0, 8)} · Agente:{' '}
                      {wf.global_agent_id ? wf.global_agent_id.slice(0, 8) : 'N/A'}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="card">
          <h3>Progreso y propuesta vinculada</h3>
          {selectedWorkflow ? (
            <div>
              <p className="muted">
                <strong>Estado:</strong> {selectedWorkflow.status}
              </p>
              <p className="muted">
                <strong>Agente:</strong> {selectedWorkflow.global_agent_id ?? 'N/A'} ·{' '}
                <strong>Contexto:</strong> {selectedWorkflow.global_context_id ?? 'N/A'}
              </p>
              <p className="muted">
                <strong>Ejecución:</strong> {selectedWorkflow.global_execution_id ?? 'N/A'} ·{' '}
                <strong>Propuesta:</strong> {selectedWorkflow.global_change_id ?? 'N/A'}
              </p>
              {selectedWorkflow.structured_summary && (
                <p className="muted">
                  <strong>Resumen solución:</strong> {selectedWorkflow.structured_summary}
                </p>
              )}
              {selectedWorkflow.error_detail && (
                <p className="feedback error" role="alert">
                  {selectedWorkflow.error_detail}
                </p>
              )}

              {selectedWorkflow.status === 'AWAITING_REVIEW' && (
                <div className="actions">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleCancelWorkflow()}
                  >
                    Cancelar workflow
                  </button>
                </div>
              )}

              {linkedProposal && linkedDiff && (
                <div>
                  <h4>Diffs en Workspace Change Manager ({linkedProposal.status})</h4>
                  {linkedDiff.items.map((item) => (
                    <pre key={item.relative_path} className="context-preview">
                      {item.diff_text || '(Sin diferencias)'}
                    </pre>
                  ))}
                  {linkedProposal.status === 'PENDING_REVIEW' && (
                    <div className="actions">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleReviewLinked('APPROVE')}
                      >
                        Aprobar propuesta
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleReviewLinked('REJECT')}
                      >
                        Rechazar propuesta
                      </button>
                    </div>
                  )}
                  {linkedProposal.status === 'APPROVED' && (
                    <div className="actions">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleApplyLinked()}
                      >
                        Aplicar mediante Workspace Change Manager
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : (
            <p className="muted">Selecciona un workflow para ver su progreso y propuesta.</p>
          )}
        </div>
      </div>
    </section>
  )
}
