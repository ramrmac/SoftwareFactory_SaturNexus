const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8080').replace(/\/$/, '')

export type HealthResponse = {
  status: string
  service: string
  version: string
}

export type Project = {
  global_project_id: string
  name: string
  status: 'ACTIVE' | 'ARCHIVED'
}

export type ProjectPage = {
  items: Project[]
  total: number
}

export type Task = {
  global_task_id: string
  global_project_id: string
  title: string
  status: string
}

export type TaskPage = {
  items: Task[]
  total: number
}

export type Workspace = {
  global_workspace_id: string
  global_project_id: string
  declared_path: string
  validation_status: 'UNVALIDATED' | 'VALID' | 'INVALID'
  enabled: boolean
  max_depth: number
  max_inventory_files: number
  max_file_bytes: number
  max_context_bytes: number
}

export type WorkspacePage = {
  items: Workspace[]
  total: number
}

export type WorkspaceValidation = {
  workspace: Workspace
  valid: boolean
  message: string
}

export type WorkspaceInventoryEntry = {
  relative_path: string
  size_bytes: number
  modified_at: string | null
}

export type WorkspaceInventory = {
  global_workspace_id: string
  entries: WorkspaceInventoryEntry[]
  excluded: { relative_path: string; reason: string }[]
  truncated: boolean
  limits: Record<string, number>
  warnings: string[]
}

export type WorkspaceContext = {
  global_context_id: string
  global_workspace_id: string
  global_project_id: string
  global_task_id: string
  global_execution_id: string | null
  generated_at: string
  context_sha256: string
  total_bytes: number
  files: {
    relative_path: string
    content: string
    sha256: string
    size_bytes: number
    encoding: string
    read_at: string
  }[]
  warnings: string[]
}

export type WorkspaceContextSummary = Omit<WorkspaceContext, 'files'> & {
  files: {
    relative_path: string
    sha256: string
    size_bytes: number
    encoding: string
    read_at: string
  }[]
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiBaseUrl}${path}`, {
    ...init,
    headers: {
      Accept: 'application/json',
      ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
      ...init?.headers,
    },
  })

  if (!response.ok) {
    let detail = `La API respondió con HTTP ${response.status}.`
    try {
      const body = (await response.json()) as { detail?: unknown }
      if (typeof body.detail === 'string') detail = body.detail
      else if (Array.isArray(body.detail)) {
        const messages = body.detail
          .map((item) =>
            item && typeof item === 'object' && 'msg' in item && typeof item.msg === 'string'
              ? item.msg
              : null,
          )
          .filter((message): message is string => message !== null)
        if (messages.length > 0) detail = `Solicitud no válida: ${messages.join('; ')}`
      }
    } catch {
      // The response may not contain JSON.
    }
    throw new Error(detail)
  }

  return (await response.json()) as T
}

export async function getHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>('/api/v1/health')
}

export async function getProjects(): Promise<ProjectPage> {
  return requestJson<ProjectPage>('/api/v1/projects?status=ACTIVE&limit=100')
}

export async function getProjectTasks(projectId: string): Promise<TaskPage> {
  return requestJson<TaskPage>(`/api/v1/projects/${projectId}/tasks?limit=100`)
}

export async function getWorkspaces(projectId: string): Promise<WorkspacePage> {
  return requestJson<WorkspacePage>(`/api/v1/projects/${projectId}/workspaces`)
}

export async function registerWorkspace(
  projectId: string,
  declaredPath: string,
): Promise<Workspace> {
  return requestJson<Workspace>(`/api/v1/projects/${projectId}/workspaces`, {
    method: 'POST',
    body: JSON.stringify({
      global_project_id: projectId,
      declared_path: declaredPath,
      confirm_registration: true,
    }),
  })
}

export async function validateWorkspace(workspaceId: string): Promise<WorkspaceValidation> {
  return requestJson<WorkspaceValidation>(`/api/v1/workspaces/${workspaceId}/validate`, {
    method: 'POST',
  })
}

export async function enableWorkspace(workspaceId: string): Promise<WorkspaceValidation> {
  return requestJson<WorkspaceValidation>(`/api/v1/workspaces/${workspaceId}/enable`, {
    method: 'POST',
  })
}

export async function disableWorkspace(workspaceId: string): Promise<Workspace> {
  return requestJson<Workspace>(`/api/v1/workspaces/${workspaceId}/disable`, {
    method: 'POST',
  })
}

export async function getWorkspaceInventory(workspaceId: string): Promise<WorkspaceInventory> {
  return requestJson<WorkspaceInventory>(`/api/v1/workspaces/${workspaceId}/inventory`, {
    method: 'POST',
    body: JSON.stringify({ confirm_inventory: true }),
  })
}

export async function createWorkspaceContext(
  workspaceId: string,
  taskId: string,
  relativePaths: string[],
  executionId: string | null,
): Promise<WorkspaceContext> {
  return requestJson<WorkspaceContext>(`/api/v1/workspaces/${workspaceId}/contexts`, {
    method: 'POST',
    body: JSON.stringify({
      task_id: taskId,
      relative_paths: relativePaths,
      confirm_read: true,
      ...(executionId ? { execution_id: executionId } : {}),
    }),
  })
}

export async function getWorkspaceContext(contextId: string): Promise<WorkspaceContext> {
  return requestJson<WorkspaceContext>(`/api/v1/workspace-contexts/${contextId}`)
}

export async function getTaskWorkspaceContexts(taskId: string): Promise<{
  items: WorkspaceContextSummary[]
  total: number
}> {
  return requestJson<{ items: WorkspaceContextSummary[]; total: number }>(
    `/api/v1/tasks/${taskId}/workspace-contexts`,
  )
}

export type AgentStatus = 'ENABLED' | 'DISABLED'

export type AgentCapability = {
  capability_code: string
  description: string
  available: boolean
  implemented: boolean
  executable: boolean
  updated_at: string
}

export type AgentProfile = {
  global_agent_id: string
  provider_id: string
  adapter_id: string
  model_id: string
  execution_mode: string
  configuration_version: number
  is_valid: boolean
  created_at: string
  updated_at: string
}

export type Agent = {
  global_agent_id: string
  slug: string
  name: string
  description: string
  agent_type: string
  provider: string
  status: AgentStatus
  created_at: string
  updated_at: string
  profile: AgentProfile | null
  capabilities: AgentCapability[]
}

export type AgentPage = {
  items: Agent[]
  total: number
  limit: number
  offset: number
}

export type AgentCandidateEvaluation = {
  agent_id: string
  slug: string
  name: string
  selected: boolean
  reasons: string[]
}

export type AgentSelectionResponse = {
  selected: boolean
  proposal_id: string | null
  proposal_expires_at: string | null
  agent_id: string | null
  slug: string | null
  name: string | null
  provider: string | null
  adapter_id: string | null
  model_id: string | null
  profile_version: number | null
  compatible_capabilities: string[]
  selection_reason: string
  discard_reasons: AgentCandidateEvaluation[]
  authorization_required: true
  policy_note: string
}

export async function getAgents(): Promise<AgentPage> {
  return requestJson<AgentPage>('/api/v1/agents?limit=100')
}

export async function initializeDefaultAgent(): Promise<Agent> {
  return requestJson<Agent>('/api/v1/agents/initialize-default', {
    method: 'POST',
  })
}

export async function enableAgent(agentId: string): Promise<Agent> {
  return requestJson<Agent>(`/api/v1/agents/${agentId}/enable`, {
    method: 'POST',
  })
}

export async function disableAgent(agentId: string): Promise<Agent> {
  return requestJson<Agent>(`/api/v1/agents/${agentId}/disable`, {
    method: 'POST',
  })
}

export async function selectAgentForRequirements(input: {
  task_type: string
  required_capabilities: string[]
  allowed_provider: string | null
  execution_mode: string
  task_id?: string | null
}): Promise<AgentSelectionResponse> {
  return requestJson<AgentSelectionResponse>('/api/v1/agents/select', {
    method: 'POST',
    body: JSON.stringify(input),
  })
}

export type ChangeOperationType = 'CREATE' | 'UPDATE'

export type ChangeProposalStatus =
  | 'PENDING_REVIEW'
  | 'APPROVED'
  | 'REJECTED'
  | 'APPLYING'
  | 'APPLIED'
  | 'FAILED'
  | 'STALE'

export type ChangeReviewDecision = 'APPROVE' | 'REJECT'

export type ChangeOperation = {
  operation_order: number
  operation_type: ChangeOperationType
  relative_path: string
  original_sha256: string | null
  proposed_sha256: string
  applied_sha256: string | null
  original_size_bytes: number | null
  proposed_size_bytes: number
}

export type ChangeReview = {
  decision: ChangeReviewDecision
  reviewer_label: string
  reviewed_proposal_sha256: string
  note: string | null
  reviewed_at: string
}

export type WorkspaceChangeProposal = {
  global_change_id: string
  global_project_id: string
  global_workspace_id: string
  title: string
  summary: string
  status: ChangeProposalStatus
  proposal_sha256: string
  total_files: number
  total_proposed_bytes: number
  error_detail: string | null
  recovery_status: string | null
  created_at: string
  updated_at: string
  applied_at: string | null
  operations: ChangeOperation[]
  review: ChangeReview | null
}

export type WorkspaceChangeProposalPage = {
  items: WorkspaceChangeProposal[]
  total: number
  limit: number
  offset: number
}

export type WorkspaceChangeDiff = {
  global_change_id: string
  proposal_sha256: string
  items: {
    operation_order: number
    operation_type: ChangeOperationType
    relative_path: string
    original_sha256: string | null
    proposed_sha256: string
    diff_text: string
  }[]
}

export async function listWorkspaceChangeProposals(
  workspaceId: string,
): Promise<WorkspaceChangeProposalPage> {
  return requestJson<WorkspaceChangeProposalPage>(
    `/api/v1/workspaces/${workspaceId}/change-proposals?limit=50`,
  )
}

export async function createWorkspaceChangeProposal(
  workspaceId: string,
  input: {
    global_project_id: string
    global_workspace_id: string
    title: string
    summary: string
    operations: {
      operation_type: ChangeOperationType
      relative_path: string
      proposed_content: string
    }[]
  },
): Promise<WorkspaceChangeProposal> {
  return requestJson<WorkspaceChangeProposal>(
    `/api/v1/workspaces/${workspaceId}/change-proposals`,
    {
      method: 'POST',
      body: JSON.stringify(input),
    },
  )
}

export async function getChangeProposalDiff(changeId: string): Promise<WorkspaceChangeDiff> {
  return requestJson<WorkspaceChangeDiff>(`/api/v1/change-proposals/${changeId}/diff`)
}

export async function reviewChangeProposal(
  changeId: string,
  input: {
    decision: ChangeReviewDecision
    reviewer_label: string
    reviewed_proposal_sha256: string
    note: string | null
  },
): Promise<WorkspaceChangeProposal> {
  return requestJson<WorkspaceChangeProposal>(`/api/v1/change-proposals/${changeId}/review`, {
    method: 'POST',
    body: JSON.stringify(input),
  })
}

export async function applyChangeProposal(
  changeId: string,
  expectedProposalSha256: string,
): Promise<WorkspaceChangeProposal> {
  return requestJson<WorkspaceChangeProposal>(`/api/v1/change-proposals/${changeId}/apply`, {
    method: 'POST',
    body: JSON.stringify({
      confirm_apply: true,
      expected_proposal_sha256: expectedProposalSha256,
    }),
  })
}

export async function getChangeProposal(changeId: string): Promise<WorkspaceChangeProposal> {
  return requestJson<WorkspaceChangeProposal>(`/api/v1/change-proposals/${changeId}`)
}

export type WorkflowStatus =
  | 'PENDING'
  | 'AGENT_SELECTED'
  | 'CONTEXT_READY'
  | 'RUNNING'
  | 'PROPOSAL_CREATED'
  | 'AWAITING_REVIEW'
  | 'APPROVED'
  | 'REJECTED'
  | 'APPLYING'
  | 'APPLIED'
  | 'FAILED'
  | 'CANCELLED'

export type DevelopmentWorkflow = {
  global_workflow_id: string
  global_project_id: string
  global_task_id: string
  global_workspace_id: string
  global_agent_id: string | null
  global_agent_proposal_id: string | null
  global_context_id: string | null
  global_execution_id: string | null
  global_change_id: string | null
  status: WorkflowStatus
  operator_label: string
  context_sha256: string | null
  result_sha256: string | null
  structured_summary: string | null
  unresolved_limitations: string[]
  error_detail: string | null
  created_at: string
  updated_at: string
  completed_at: string | null
}

export type DevelopmentWorkflowPage = {
  items: DevelopmentWorkflow[]
  total: number
  limit: number
  offset: number
}

export async function listProjectDevelopmentWorkflows(
  projectId: string,
): Promise<DevelopmentWorkflowPage> {
  return requestJson<DevelopmentWorkflowPage>(
    `/api/v1/projects/${projectId}/development-workflows?limit=50`,
  )
}

export async function startDevelopmentWorkflow(input: {
  global_task_id: string
  global_workspace_id: string
  context_relative_paths: string[]
  operator_label: string
}): Promise<DevelopmentWorkflow> {
  return requestJson<DevelopmentWorkflow>('/api/v1/development-workflows', {
    method: 'POST',
    body: JSON.stringify({
      ...input,
      confirm_execution: true,
    }),
  })
}

export async function cancelDevelopmentWorkflow(
  workflowId: string,
  reason: string,
): Promise<DevelopmentWorkflow> {
  return requestJson<DevelopmentWorkflow>(`/api/v1/development-workflows/${workflowId}/cancel`, {
    method: 'POST',
    body: JSON.stringify({ reason }),
  })
}
