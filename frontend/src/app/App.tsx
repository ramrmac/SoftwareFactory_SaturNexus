import { useEffect, useState } from 'react'
import { getHealth, type HealthResponse } from '../services/api'
import { ConnectionStatus } from '../components/ConnectionStatus'
import { AgentManagerDashboard } from '../components/AgentManagerDashboard'
import { DevelopmentWorkflowDashboard } from '../components/DevelopmentWorkflowDashboard'
import { WorkspaceChangeDashboard } from '../components/WorkspaceChangeDashboard'
import { WorkspaceDashboard } from '../components/WorkspaceDashboard'

type ConnectionState = 'loading' | 'connected' | 'disconnected'

export function App() {
  const [state, setState] = useState<ConnectionState>('loading')
  const [health, setHealth] = useState<HealthResponse | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true

    getHealth()
      .then((result) => {
        if (!active) return
        setHealth(result)
        setError(null)
        setState('connected')
      })
      .catch((reason: unknown) => {
        if (!active) return
        setHealth(null)
        setError(reason instanceof Error ? reason.message : 'No se pudo contactar la API.')
        setState('disconnected')
      })

    return () => {
      active = false
    }
  }, [])

  return (
    <main className="shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="Saturn Nexus inicio">
          <span className="brand-mark" aria-hidden="true">S</span>
          <span>Saturn Nexus</span>
        </a>
        <span className="phase-label">FOUNDATION 1K</span>
      </header>

      <section className="hero" aria-labelledby="page-title">
        <p className="eyebrow">SOFTWARE FACTORY · CONTROLLED AUTONOMY</p>
        <h1 id="page-title">Un espacio para construir<br />con claridad y control.</h1>
        <p className="intro">
          Saturn Nexus establece una base modular para coordinar el trabajo de software,
          con supervisión humana en cada etapa.
        </p>

        <ConnectionStatus state={state} />

        {state === 'connected' && health && (
          <p className="connection-detail" role="status">
            {health.service} · versión {health.version}
          </p>
        )}
        {state === 'disconnected' && error && (
          <p className="connection-detail error-detail" role="status">
            {error} Inicia el backend para consultar su estado.
          </p>
        )}
      </section>

      <DevelopmentWorkflowDashboard />

      <WorkspaceChangeDashboard />

      <AgentManagerDashboard />

      <WorkspaceDashboard />

      <footer className="footer">
        <span>Workspace Change Manager, Agent Manager &amp; Context · Autonomía controlada</span>
        <span>API · /api/v1/change-proposals · /api/v1/agents · /api/v1/workspaces</span>
      </footer>
    </main>
  )
}
