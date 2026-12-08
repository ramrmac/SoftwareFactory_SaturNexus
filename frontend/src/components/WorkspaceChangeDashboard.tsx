import { useEffect, useState } from 'react'
import {
  applyChangeProposal,
  createWorkspaceChangeProposal,
  getChangeProposalDiff,
  getProjects,
  getWorkspaces,
  listWorkspaceChangeProposals,
  reviewChangeProposal,
  type ChangeOperationType,
  type ChangeProposalStatus,
  type ChangeReviewDecision,
  type Project,
  type Workspace,
  type WorkspaceChangeDiff,
  type WorkspaceChangeProposal,
} from '../services/api'

const STATUS_LABELS: Record<ChangeProposalStatus, string> = {
  PENDING_REVIEW: 'Pendiente de revisión',
  APPROVED: 'Aprobada',
  REJECTED: 'Rechazada',
  APPLYING: 'Aplicación en curso',
  APPLIED: 'Aplicada',
  FAILED: 'Fallida',
  STALE: 'Desactualizada (STALE)',
}

export function WorkspaceChangeDashboard() {
  const [projects, setProjects] = useState<Project[]>([])
  const [projectId, setProjectId] = useState('')
  const [workspaces, setWorkspaces] = useState<Workspace[]>([])
  const [workspaceId, setWorkspaceId] = useState('')
  const [proposals, setProposals] = useState<WorkspaceChangeProposal[]>([])
  const [selectedChangeId, setSelectedChangeId] = useState('')
  const [diff, setDiff] = useState<WorkspaceChangeDiff | null>(null)

  const [title, setTitle] = useState('')
  const [summary, setSummary] = useState('')
  const [operationType, setOperationType] = useState<ChangeOperationType>('CREATE')
  const [relativePath, setRelativePath] = useState('')
  const [proposedContent, setProposedContent] = useState('')

  const [reviewerLabel, setReviewerLabel] = useState('operator')
  const [reviewNote, setReviewNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const selectedProposal =
    proposals.find((item) => item.global_change_id === selectedChangeId) ?? null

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
      setWorkspaces([])
      setWorkspaceId('')
      return
    }
    let active = true
    getWorkspaces(projectId)
      .then((page) => {
        if (!active) return
        setWorkspaces(page.items)
        setWorkspaceId((current) =>
          page.items.some((item) => item.global_workspace_id === current)
            ? current
            : page.items[0]?.global_workspace_id || '',
        )
      })
      .catch((reason: unknown) => {
        if (active) {
          setError(reason instanceof Error ? reason.message : 'No se pudieron cargar los workspaces.')
        }
      })
    return () => {
      active = false
    }
  }, [projectId])

  useEffect(() => {
    if (!workspaceId) {
      setProposals([])
      setSelectedChangeId('')
      setDiff(null)
      return
    }
    let active = true
    listWorkspaceChangeProposals(workspaceId)
      .then((page) => {
        if (!active) return
        setProposals(page.items)
        setSelectedChangeId((current) =>
          page.items.some((item) => item.global_change_id === current)
            ? current
            : page.items[0]?.global_change_id || '',
        )
      })
      .catch((reason: unknown) => {
        if (active) {
          setError(reason instanceof Error ? reason.message : 'No se pudieron cargar las propuestas.')
        }
      })
    return () => {
      active = false
    }
  }, [workspaceId])

  useEffect(() => {
    if (!selectedChangeId) {
      setDiff(null)
      return
    }
    let active = true
    getChangeProposalDiff(selectedChangeId)
      .then((result) => {
        if (active) setDiff(result)
      })
      .catch(() => {
        if (active) setDiff(null)
      })
    return () => {
      active = false
    }
  }, [selectedChangeId])

  async function refreshProposals(preferredId?: string) {
    if (!workspaceId) return
    const page = await listWorkspaceChangeProposals(workspaceId)
    setProposals(page.items)
    const target = preferredId || selectedChangeId
    const resolvedId = page.items.some((item) => item.global_change_id === target)
      ? target
      : page.items[0]?.global_change_id || ''
    setSelectedChangeId(resolvedId)
    if (resolvedId) {
      setDiff(await getChangeProposalDiff(resolvedId))
    }
  }

  async function handlePropose() {
    if (!projectId || !workspaceId) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const created = await createWorkspaceChangeProposal(workspaceId, {
        global_project_id: projectId,
        global_workspace_id: workspaceId,
        title,
        summary,
        operations: [
          {
            operation_type: operationType,
            relative_path: relativePath,
            proposed_content: proposedContent,
          },
        ],
      })
      await refreshProposals(created.global_change_id)
      setTitle('')
      setSummary('')
      setRelativePath('')
      setProposedContent('')
      setNotice(
        `Propuesta registrada en estado ${STATUS_LABELS[created.status]} (sin modificar archivos del workspace).`,
      )
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : 'No se pudo crear la propuesta.')
    } finally {
      setBusy(false)
    }
  }

  async function handleReview(decision: ChangeReviewDecision) {
    if (!selectedProposal) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const updated = await reviewChangeProposal(selectedProposal.global_change_id, {
        decision,
        reviewer_label: reviewerLabel,
        reviewed_proposal_sha256: selectedProposal.proposal_sha256,
        note: reviewNote.trim() || null,
      })
      await refreshProposals(updated.global_change_id)
      setNotice(`Propuesta marcada como ${STATUS_LABELS[updated.status]}.`)
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : 'No se pudo registrar la revisión.')
    } finally {
      setBusy(false)
    }
  }

  async function handleApply() {
    if (!selectedProposal) return
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const updated = await applyChangeProposal(
        selectedProposal.global_change_id,
        selectedProposal.proposal_sha256,
      )
      await refreshProposals(updated.global_change_id)
      setNotice(`Aplicación verificada: ${STATUS_LABELS[updated.status]}.`)
    } catch (reason: unknown) {
      await refreshProposals(selectedProposal.global_change_id).catch(() => undefined)
      setError(reason instanceof Error ? reason.message : 'Error al aplicar la propuesta.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="workspace-panel" aria-labelledby="workspace-change-title">
      <div className="panel-header">
        <div>
          <p className="eyebrow">WORKSPACE CHANGE MANAGER · REVISIÓN HUMANA OBLIGATORIA</p>
          <h2 id="workspace-change-title">Propuestas de cambios en archivos</h2>
          <p className="muted">
            Las propuestas no modifican el workspace. Solo una aprobación humana explícita vinculada
            al hash exacto habilita la aplicación controlada.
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
          Workspace
          <select value={workspaceId} onChange={(e) => setWorkspaceId(e.target.value)}>
            {workspaces.map((w) => (
              <option key={w.global_workspace_id} value={w.global_workspace_id}>
                {w.declared_path} ({w.enabled ? 'ENABLED' : 'DISABLED'})
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="workspace-grid">
        <div className="card">
          <h3>Nueva propuesta (UTF-8)</h3>
          <div className="field-row">
            <label>
              Título
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Ej. Agregar nota de arquitectura"
              />
            </label>
            <label>
              Operación
              <select
                value={operationType}
                onChange={(e) => setOperationType(e.target.value as ChangeOperationType)}
              >
                <option value="CREATE">CREATE (archivo nuevo)</option>
                <option value="UPDATE">UPDATE (archivo existente)</option>
              </select>
            </label>
          </div>
          <label>
            Ruta relativa en el workspace
            <input
              type="text"
              value={relativePath}
              onChange={(e) => setRelativePath(e.target.value)}
              placeholder="docs/nota.md"
            />
          </label>
          <label>
            Resumen
            <input
              type="text"
              value={summary}
              onChange={(e) => setSummary(e.target.value)}
              placeholder="Motivo del cambio"
            />
          </label>
          <label>
            Contenido UTF-8 propuesto
            <textarea
              rows={5}
              value={proposedContent}
              onChange={(e) => setProposedContent(e.target.value)}
            />
          </label>
          <div className="actions">
            <button
              type="button"
              disabled={busy || !workspaceId || !title.trim() || !relativePath.trim()}
              onClick={() => void handlePropose()}
            >
              Crear propuesta
            </button>
          </div>
        </div>

        <div className="card">
          <h3>Propuestas registradas</h3>
          {proposals.length === 0 ? (
            <p className="muted">No hay propuestas registradas para este workspace.</p>
          ) : (
            <ul className="workspace-list">
              {proposals.map((item) => (
                <li
                  key={item.global_change_id}
                  className={item.global_change_id === selectedChangeId ? 'selected' : ''}
                >
                  <button
                    type="button"
                    className="list-select"
                    onClick={() => setSelectedChangeId(item.global_change_id)}
                  >
                    <strong>{item.title}</strong>
                    <span>
                      {STATUS_LABELS[item.status]} · {item.total_files} archivo(s) ·{' '}
                      {item.total_proposed_bytes} bytes
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="card">
          <h3>Revisión, diff y aplicación</h3>
          {selectedProposal ? (
            <div>
              <p className="muted">
                <strong>Estado:</strong> {STATUS_LABELS[selectedProposal.status]} (
                {selectedProposal.status})
              </p>
              <p className="muted">
                <strong>Hash propuesta:</strong> {selectedProposal.proposal_sha256}
              </p>
              {selectedProposal.recovery_status && (
                <p className="muted">
                  <strong>Estado recuperación:</strong> {selectedProposal.recovery_status}
                </p>
              )}
              {selectedProposal.error_detail && (
                <p className="feedback error" role="alert">
                  {selectedProposal.error_detail}
                </p>
              )}

              <h4>Archivos afectados</h4>
              <ul className="workspace-list">
                {selectedProposal.operations.map((op) => (
                  <li key={op.relative_path}>
                    <div className="list-select">
                      <strong>
                        [{op.operation_type}] {op.relative_path}
                      </strong>
                      <span>
                        Propuesto: {op.proposed_size_bytes} B · SHA: {op.proposed_sha256.slice(0, 12)}
                        {op.applied_sha256 ? ` · Aplicado: ${op.applied_sha256.slice(0, 12)}` : ''}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>

              {diff && (
                <div>
                  <h4>Diff</h4>
                  {diff.items.map((item) => (
                    <pre key={item.relative_path} className="context-preview">
                      {item.diff_text || '(Sin diferencias)'}
                    </pre>
                  ))}
                </div>
              )}

              {selectedProposal.status === 'PENDING_REVIEW' && (
                <div>
                  <div className="field-row">
                    <label>
                      Revisor
                      <input
                        type="text"
                        value={reviewerLabel}
                        onChange={(e) => setReviewerLabel(e.target.value)}
                      />
                    </label>
                    <label>
                      Nota de revisión
                      <input
                        type="text"
                        value={reviewNote}
                        onChange={(e) => setReviewNote(e.target.value)}
                        placeholder="Opcional"
                      />
                    </label>
                  </div>
                  <div className="actions">
                    <button
                      type="button"
                      disabled={busy || !reviewerLabel.trim()}
                      onClick={() => void handleReview('APPROVE')}
                    >
                      Aprobar propuesta
                    </button>
                    <button
                      type="button"
                      disabled={busy || !reviewerLabel.trim()}
                      onClick={() => void handleReview('REJECT')}
                    >
                      Rechazar propuesta
                    </button>
                  </div>
                </div>
              )}

              {selectedProposal.status === 'APPROVED' && (
                <div className="actions">
                  <button type="button" disabled={busy} onClick={() => void handleApply()}>
                    Aplicar cambios aprobados
                  </button>
                </div>
              )}
            </div>
          ) : (
            <p className="muted">Selecciona una propuesta para revisar su diff y estado.</p>
          )}
        </div>
      </div>
    </section>
  )
}
