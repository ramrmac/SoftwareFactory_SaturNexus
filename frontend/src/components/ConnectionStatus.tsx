type ConnectionStatusProps = {
  state: 'loading' | 'connected' | 'disconnected'
}

const labels = {
  loading: 'Consultando backend',
  connected: 'Backend conectado',
  disconnected: 'Backend desconectado',
} as const

export function ConnectionStatus({ state }: ConnectionStatusProps) {
  return (
    <div className={`connection connection--${state}`} aria-live="polite">
      <span className="connection-dot" aria-hidden="true" />
      <span>{labels[state]}</span>
    </div>
  )
}
