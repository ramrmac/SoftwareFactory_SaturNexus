import { useEffect, useState } from 'react'
import {
  disableAgent,
  enableAgent,
  getAgents,
  initializeDefaultAgent,
  selectAgentForRequirements,
  type Agent,
  type AgentSelectionResponse,
} from '../services/api'

export function AgentManagerDashboard() {
  const [agents, setAgents] = useState<Agent[]>([])
  const [selectedAgentId, setSelectedAgentId] = useState('')
  const [taskType, setTaskType] = useState('TEXT_ONLY')
  const [executionMode, setExecutionMode] = useState('TEXT_ONLY')
  const [requiredCapability, setRequiredCapability] = useState('TEXT_ONLY')
  const [allowedProvider, setAllowedProvider] = useState('ollama')
  const [selectionResult, setSelectionResult] = useState<AgentSelectionResponse | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const selectedAgent = agents.find((agent) => agent.global_agent_id === selectedAgentId) ?? null

  async function refreshAgents(preferredId?: string) {
    const page = await getAgents()
    setAgents(page.items)
    setSelectedAgentId((current) => {
      const target = preferredId || current
      if (target && page.items.some((item) => item.global_agent_id === target)) {
        return target
      }
      return page.items[0]?.global_agent_id ?? ''
    })
  }

  useEffect(() => {
    let active = true
    getAgents()
      .then((page) => {
        if (!active) return
        setAgents(page.items)
        setSelectedAgentId((current) => current || page.items[0]?.global_agent_id || '')
      })
      .catch((reason: unknown) => {
        if (active) {
          setError(reason instanceof Error ? reason.message : 'No se pudieron cargar los agentes.')
        }
      })
    return () => {
      active = false
    }
  }, [])

  async function handleInitializeDefault() {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const created = await initializeDefaultAgent()
      await refreshAgents(created.global_agent_id)
      setNotice(`Agente inicial verificado: ${created.name} (${created.slug}).`)
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : 'No se pudo inicializar el agente local.')
    } finally {
      setBusy(false)
    }
  }

  async function handleToggleAgent(agent: Agent) {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const updated =
        agent.status === 'ENABLED'
          ? await disableAgent(agent.global_agent_id)
          : await enableAgent(agent.global_agent_id)
      await refreshAgents(updated.global_agent_id)
      setNotice(
        updated.status === 'ENABLED'
          ? `Agente ${updated.name} habilitado.`
          : `Agente ${updated.name} deshabilitado.`,
      )
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : 'No se pudo actualizar el estado del agente.')
    } finally {
      setBusy(false)
    }
  }

  async function handleEvaluateCompatibility() {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const result = await selectAgentForRequirements({
        task_type: taskType,
        required_capabilities: [requiredCapability],
        allowed_provider: allowedProvider.trim() || null,
        execution_mode: executionMode,
      })
      setSelectionResult(result)
      setNotice('Evaluación determinista completada (propuesta sin autorización automática).')
    } catch (reason: unknown) {
      setSelectionResult(null)
      setError(reason instanceof Error ? reason.message : 'No se pudo evaluar compatibilidad.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="workspace-panel" aria-labelledby="agent-manager-title">
      <div className="panel-header">
        <div>
          <p className="eyebrow">AGENT MANAGER · REGISTRO Y SELECCIÓN DETERMINISTA</p>
          <h2 id="agent-manager-title">Agentes registrados</h2>
          <p className="muted">
            PI + Ollama Local es el único agente ejecutor inicial. La selección es una propuesta y
            no otorga autorización de ejecución.
          </p>
        </div>
        <button
          type="button"
          className="secondary-btn"
          disabled={busy}
          onClick={() => void handleInitializeDefault()}
        >
          Inicializar PI + Ollama Local
        </button>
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
          <h3>Registro de agentes</h3>
          {agents.length === 0 ? (
            <p className="muted">No hay agentes registrados todavía en la base de datos.</p>
          ) : (
            <ul className="workspace-list">
              {agents.map((agent) => (
                <li
                  key={agent.global_agent_id}
                  className={agent.global_agent_id === selectedAgentId ? 'selected' : ''}
                >
                  <button
                    type="button"
                    className="list-select"
                    onClick={() => setSelectedAgentId(agent.global_agent_id)}
                  >
                    <strong>{agent.name}</strong>
                    <span>
                      {agent.slug} · {agent.provider} · {agent.profile?.model_id ?? 'sin modelo'} ·{' '}
                      {agent.status}
                    </span>
                  </button>
                  <div className="actions">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleToggleAgent(agent)}
                    >
                      {agent.status === 'ENABLED' ? 'Deshabilitar' : 'Habilitar'}
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="card">
          <h3>Perfil y capacidades</h3>
          {selectedAgent ? (
            <div>
              <p className="muted">
                <strong>ID:</strong> {selectedAgent.global_agent_id}
              </p>
              <p className="muted">
                <strong>Estado:</strong> {selectedAgent.status} · <strong>Tipo:</strong>{' '}
                {selectedAgent.agent_type}
              </p>
              {selectedAgent.profile ? (
                <div className="muted">
                  <p>
                    <strong>Proveedor / Adaptador:</strong> {selectedAgent.profile.provider_id} /{' '}
                    {selectedAgent.profile.adapter_id}
                  </p>
                  <p>
                    <strong>Modelo:</strong> {selectedAgent.profile.model_id} ·{' '}
                    <strong>Modo:</strong> {selectedAgent.profile.execution_mode} ·{' '}
                    <strong>Versión perfil:</strong> v{selectedAgent.profile.configuration_version}
                  </p>
                  <p>
                    <strong>Perfil válido:</strong> {selectedAgent.profile.is_valid ? 'Sí' : 'No'}
                  </p>
                </div>
              ) : (
                <p className="muted">Este agente no tiene perfil configurado.</p>
              )}

              <h4>Capacidades declaradas</h4>
              <ul className="workspace-list">
                {selectedAgent.capabilities.map((cap) => (
                  <li key={cap.capability_code}>
                    <div className="list-select">
                      <strong>{cap.capability_code}</strong>
                      <span>
                        Disponible: {cap.available ? 'Sí' : 'No'} · Implementada:{' '}
                        {cap.implemented ? 'Sí' : 'No'} · Ejecutable:{' '}
                        {cap.executable ? 'Sí' : 'No'}
                      </span>
                      <span>{cap.description}</span>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            <p className="muted">Selecciona un agente para consultar su perfil y capacidades.</p>
          )}
        </div>

        <div className="card">
          <h3>Compatibilidad determinista</h3>
          <div className="field-row">
            <label>
              Tipo de tarea
              <input
                type="text"
                value={taskType}
                onChange={(event) => setTaskType(event.target.value)}
              />
            </label>
            <label>
              Capacidad requerida
              <select
                value={requiredCapability}
                onChange={(event) => setRequiredCapability(event.target.value)}
              >
                <option value="TEXT_ONLY">TEXT_ONLY</option>
                <option value="STRUCTURED_OUTPUT">STRUCTURED_OUTPUT (no implementada)</option>
              </select>
            </label>
          </div>
          <div className="field-row">
            <label>
              Modo de ejecución
              <input
                type="text"
                value={executionMode}
                onChange={(event) => setExecutionMode(event.target.value)}
              />
            </label>
            <label>
              Proveedor permitido
              <input
                type="text"
                value={allowedProvider}
                onChange={(event) => setAllowedProvider(event.target.value)}
                placeholder="ollama"
              />
            </label>
          </div>
          <div className="actions">
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleEvaluateCompatibility()}
            >
              Evaluar candidato
            </button>
          </div>

          {selectionResult && (
            <div className="context-result" aria-live="polite">
              <p>
                <strong>Resultado:</strong>{' '}
                {selectionResult.selected
                  ? `${selectionResult.name} (${selectionResult.slug})`
                  : 'Sin candidato compatible'}
              </p>
              <p className="muted">{selectionResult.selection_reason}</p>
              <p className="muted">{selectionResult.policy_note}</p>
              {selectionResult.discard_reasons.length > 0 && (
                <ul className="muted">
                  {selectionResult.discard_reasons.map((item) => (
                    <li key={item.agent_id}>
                      {item.slug}: {item.reasons.join('; ')}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      </div>
    </section>
  )
}
