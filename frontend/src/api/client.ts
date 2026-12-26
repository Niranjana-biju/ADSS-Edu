import type {
  ActionItem,
  ActionItemDetail,
  AssistantConversationDetail,
  AssistantConversationSummary,
  AssistantResponse,
  AssistantSource,
  DecisionHistoryItem,
  DemoAccount,
  ExtractedMeeting,
  Issue,
  IssueDetail,
  MeetingSummary,
  MomDetail,
  MomListItem,
  MomJobStatus,
  OllamaStatus,
  PaginatedResult,
  PersonalNote,
  Policy,
  Proposal,
  ProposalDetail,
  ReviewAction,
  Thread,
  ThreadDetail,
  User,
} from '../types';

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '');
const TOKEN_KEY = 'adss_access_token';

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null): void {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function rawFetch(path: string, options: RequestInit = {}): Promise<Response> {
  const token = getToken();
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string>),
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  if (!(options.body instanceof FormData) && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }
  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (res.status === 401 && path !== '/api/auth/login') {
    setToken(null);
    window.dispatchEvent(new Event('adss:unauthorized'));
  }
  return res;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await rawFetch(path, options);
  if (res.status === 204) return undefined as T;

  let data: unknown = null;
  const contentType = res.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    data = await res.json();
  } else {
    const text = await res.text();
    data = text ? { detail: text } : null;
  }

  if (!res.ok) {
    const errObj = data as { detail?: string } | null;
    throw new ApiError(errObj?.detail || `Request failed (${res.status})`, res.status);
  }
  return data as T;
}

async function requestPaged<T>(path: string): Promise<PaginatedResult<T>> {
  const res = await rawFetch(path);
  const data = (await res.json()) as T[] | { detail?: string };
  if (!res.ok) {
    throw new ApiError((data as { detail?: string })?.detail || `Request failed (${res.status})`, res.status);
  }
  const totalHeader = res.headers.get('X-Total-Count');
  const items = Array.isArray(data) ? data : [];
  return { items, total: totalHeader ? Number(totalHeader) : items.length };
}

// Tiny client cache for Ollama status so navigation doesn't repeatedly ping backend
let statusCache: { ts: number; data: OllamaStatus } | null = null;

export interface StreamHandlers {
  onMeta?: (meta: {
    sources: AssistantSource[];
    retrieval_mode: string;
    model_used?: string | null;
    cached?: boolean;
    conversation_id?: number | null;
    conversation_title?: string | null;
    user_message_id?: number | null;
  }) => void;
  onToken?: (text: string) => void;
  onDone?: (info: {
    elapsed_ms?: number;
    cached?: boolean;
    conversation_id?: number | null;
    assistant_message_id?: number | null;
  }) => void;
  onError?: (warning: string) => void;
}

export const api = {
  // Auth & Users
  login: (email: string, password: string) =>
    request<{ access_token: string; user: User }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),
  registerFaculty: (payload: {
    full_name: string;
    email: string;
    password: string;
    confirm_password: string;
    college_name: string;
    department: string;
  }) =>
    request<User>('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  me: () => request<User>('/api/auth/me'),
  listUsers: () => request<User[]>('/api/auth/users'),
  demoAccounts: () => request<DemoAccount[]>('/api/auth/demo-accounts'),

  // Dashboards (independent parallel endpoints)
  dashboardCounts: () => request<{ open_issues: number; pending_proposals: number; upcoming_deadlines: number; overdue_actions: number; awaiting_review: number }>('/api/dashboard/counts'),
  dashboardTopIssues: () => request<any[]>('/api/dashboard/top-issues'),
  dashboardUpcomingDeadlines: () => request<any[]>('/api/dashboard/upcoming-deadlines'),
  dashboardRecentProposals: () => request<any[]>('/api/dashboard/recent-proposals'),
  dashboardRecentActivity: () => request<any[]>('/api/dashboard/recent-activity'),
  facultyDashboard: () => request<any>('/api/dashboard/faculty'),
  hodDashboard: () => request<any>('/api/dashboard/hod'),

  // MOMs
  listMoms: (params?: { search?: string; status?: string; limit?: number; offset?: number }) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set('search', params.search);
    if (params?.status) qs.set('status', params.status);
    if (params?.limit) qs.set('limit', String(params.limit));
    if (params?.offset) qs.set('offset', String(params.offset));
    return request<MomListItem[]>(`/api/moms${qs.toString() ? `?${qs}` : ''}`);
  },
  listMomsPaged: (params?: { search?: string; status?: string; limit?: number; offset?: number }) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set('search', params.search);
    if (params?.status) qs.set('status', params.status);
    if (params?.limit) qs.set('limit', String(params.limit));
    if (params?.offset !== undefined) qs.set('offset', String(params.offset));
    return requestPaged<MomListItem>(`/api/moms${qs.toString() ? `?${qs}` : ''}`);
  },
  getMom: (id: number) => request<MomDetail>(`/api/moms/${id}`),
  getMomJobStatus: (id: number) => request<MomJobStatus>(`/api/moms/${id}/job-status`),
  uploadMom: (file: File, titleHint?: string, asyncJob = true) => {
    const form = new FormData();
    form.append('file', file);
    if (titleHint) form.append('title_hint', titleHint);
    return request<MomDetail>(`/api/moms/upload${asyncJob ? '?async_job=true' : ''}`, { method: 'POST', body: form });
  },
  retryExtraction: (id: number, asyncJob = true) =>
    request<MomDetail>(`/api/moms/${id}/retry-extraction${asyncJob ? '?async_job=true' : ''}`, { method: 'POST' }),
  verifyMom: (id: number, meetings: ExtractedMeeting[]) =>
    request<MomDetail>(`/api/moms/${id}/verify`, {
      method: 'POST',
      body: JSON.stringify({ meetings }),
    }),
  downloadMomBlob: async (id: number, filename: string) => {
    const res = await rawFetch(`/api/moms/${id}/download`);
    if (!res.ok) throw new ApiError('Failed to download document', res.status);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
  deleteMom: (id: number) => request<void>(`/api/moms/${id}`, { method: 'DELETE' }),

  // Meetings
  listMeetings: (params?: { search?: string; thread_id?: number }) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set('search', params.search);
    if (params?.thread_id) qs.set('thread_id', String(params.thread_id));
    return request<MeetingSummary[]>(`/api/meetings${qs.toString() ? `?${qs}` : ''}`);
  },

  // Threads
  listThreads: (params?: { search?: string; status?: string }) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set('search', params.search);
    if (params?.status) qs.set('status', params.status);
    return request<Thread[]>(`/api/threads${qs.toString() ? `?${qs}` : ''}`);
  },
  createThread: (payload: { title: string; description?: string; category?: string }) =>
    request<Thread>('/api/threads', { method: 'POST', body: JSON.stringify(payload) }),
  getThread: (id: number) => request<ThreadDetail>(`/api/threads/${id}`),
  updateThread: (id: number, payload: Partial<{ title: string; description: string; category: string; status: string }>) =>
    request<Thread>(`/api/threads/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),

  // Issues
  listIssues: (params?: { search?: string; status?: string; priority?: string; thread_id?: number }) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set('search', params.search);
    if (params?.status) qs.set('status', params.status);
    if (params?.priority) qs.set('priority', params.priority);
    if (params?.thread_id) qs.set('thread_id', String(params.thread_id));
    return request<Issue[]>(`/api/issues${qs.toString() ? `?${qs}` : ''}`);
  },
  listIssuesPaged: (params?: { search?: string; status?: string; priority?: string; limit?: number; offset?: number }) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set('search', params.search);
    if (params?.status) qs.set('status', params.status);
    if (params?.priority) qs.set('priority', params.priority);
    if (params?.limit) qs.set('limit', String(params.limit));
    if (params?.offset !== undefined) qs.set('offset', String(params.offset));
    return requestPaged<Issue>(`/api/issues${qs.toString() ? `?${qs}` : ''}`);
  },
  getIssue: (id: number) => request<IssueDetail>(`/api/issues/${id}`),
  createIssue: (payload: Record<string, unknown>) =>
    request<Issue>('/api/issues', { method: 'POST', body: JSON.stringify(payload) }),
  updateIssue: (id: number, payload: Record<string, unknown>) =>
    request<Issue>(`/api/issues/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),

  // Action Items
  listActionItemsPaged: (params?: {
    search?: string;
    status?: string;
    priority?: string;
    scope?: 'my' | 'all';
    overdue_only?: boolean;
    limit?: number;
    offset?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set('search', params.search);
    if (params?.status) qs.set('status', params.status);
    if (params?.priority) qs.set('priority', params.priority);
    if (params?.scope) qs.set('scope', params.scope);
    if (params?.overdue_only) qs.set('overdue_only', 'true');
    if (params?.limit) qs.set('limit', String(params.limit));
    if (params?.offset !== undefined) qs.set('offset', String(params.offset));
    return requestPaged<ActionItem>(`/api/action-items${qs.toString() ? `?${qs}` : ''}`);
  },
  getActionItem: (id: number) => request<ActionItemDetail>(`/api/action-items/${id}`),
  createActionItem: (payload: Record<string, unknown>) =>
    request<ActionItem>('/api/action-items', { method: 'POST', body: JSON.stringify(payload) }),
  updateActionItem: (id: number, payload: Record<string, unknown>) =>
    request<ActionItemDetail>(`/api/action-items/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),

  // Proposals
  listProposals: (params?: { search?: string; status?: string }) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set('search', params.search);
    if (params?.status) qs.set('status', params.status);
    return request<Proposal[]>(`/api/proposals${qs.toString() ? `?${qs}` : ''}`);
  },
  listProposalsPaged: (params?: { search?: string; status?: string; limit?: number; offset?: number }) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set('search', params.search);
    if (params?.status) qs.set('status', params.status);
    if (params?.limit) qs.set('limit', String(params.limit));
    if (params?.offset !== undefined) qs.set('offset', String(params.offset));
    return requestPaged<Proposal>(`/api/proposals${qs.toString() ? `?${qs}` : ''}`);
  },
  getProposal: (id: number) => request<ProposalDetail>(`/api/proposals/${id}`),
  createProposal: (payload: Record<string, unknown>) =>
    request<Proposal>('/api/proposals', { method: 'POST', body: JSON.stringify(payload) }),
  updateProposal: (id: number, payload: Record<string, unknown>) =>
    request<Proposal>(`/api/proposals/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  submitProposal: (id: number) =>
    request<Proposal>(`/api/proposals/${id}/submit`, { method: 'POST' }),
  reviewProposal: (id: number, payload: { action: ReviewAction; remarks?: string; effective_date?: string }) =>
    request<ProposalDetail>(`/api/proposals/${id}/review`, { method: 'POST', body: JSON.stringify(payload) }),

  // Policies & Decision History
  listPolicies: (params?: { search?: string }) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set('search', params.search);
    return request<Policy[]>(`/api/policies${qs.toString() ? `?${qs}` : ''}`);
  },
  listHistory: (params?: { search?: string; event_type?: string }) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set('search', params.search);
    if (params?.event_type) qs.set('event_type', params.event_type);
    return request<DecisionHistoryItem[]>(`/api/policies/history${qs.toString() ? `?${qs}` : ''}`);
  },

  // AI Assistant
  assistantStatus: async (force = false): Promise<OllamaStatus> => {
    if (!force && statusCache && Date.now() - statusCache.ts < 30000) {
      return statusCache.data;
    }
    const data = await request<OllamaStatus>('/api/assistant/status');
    statusCache = { ts: Date.now(), data };
    return data;
  },
  askAssistant: (question: string, thread_id?: number, conversation_id?: number | null) =>
    request<AssistantResponse>('/api/assistant/ask', {
      method: 'POST',
      body: JSON.stringify({ question, thread_id, conversation_id: conversation_id ?? undefined }),
    }),
  askAssistantStream: async (
    question: string,
    handlers: StreamHandlers,
    signal?: AbortSignal,
    thread_id?: number,
    conversation_id?: number | null
  ) => {
    const res = await rawFetch('/api/assistant/ask/stream', {
      method: 'POST',
      body: JSON.stringify({ question, thread_id, conversation_id: conversation_id ?? undefined }),
      signal,
    });
    if (!res.ok || !res.body) {
      throw new ApiError(`Assistant stream failed (${res.status})`, res.status);
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const frames = buffer.split('\n\n');
      buffer = frames.pop() || '';

      for (const frame of frames) {
        let eventName = 'message';
        let dataStr = '';
        for (const line of frame.split('\n')) {
          if (line.startsWith('event:')) eventName = line.slice(6).trim();
          else if (line.startsWith('data:')) dataStr += line.slice(5).trim();
        }
        if (!dataStr) continue;
        try {
          const parsed = JSON.parse(dataStr);
          if (eventName === 'meta') handlers.onMeta?.(parsed);
          else if (eventName === 'token') handlers.onToken?.(parsed.text || '');
          else if (eventName === 'done') handlers.onDone?.(parsed);
          else if (eventName === 'error') handlers.onError?.(parsed.warning || 'Generation error');
        } catch {
          // ignore partial JSON frame
        }
      }
    }
  },
  reindexAssistant: () =>
    request<{ indexed_chunks: number; vectors_generated: boolean }>('/api/assistant/reindex', {
      method: 'POST',
    }),
  listConversations: (search?: string) => {
    const qs = new URLSearchParams();
    if (search && search.trim()) qs.set('search', search.trim());
    return request<AssistantConversationSummary[]>(`/api/assistant/conversations${qs.toString() ? `?${qs}` : ''}`);
  },
  createConversation: (title?: string) =>
    request<AssistantConversationSummary>('/api/assistant/conversations', {
      method: 'POST',
      body: JSON.stringify({ title }),
    }),
  getConversation: (id: number) =>
    request<AssistantConversationDetail>(`/api/assistant/conversations/${id}`),
  renameConversation: (id: number, title: string) =>
    request<AssistantConversationSummary>(`/api/assistant/conversations/${id}`, {
      method: 'PATCH',
      body: JSON.stringify({ title }),
    }),
  deleteConversation: (id: number) =>
    request<void>(`/api/assistant/conversations/${id}`, { method: 'DELETE' }),

  // Personal Notes (strictly private to owner)
  listNotes: (params?: { action_item_id?: number; search?: string }) => {
    const qs = new URLSearchParams();
    if (params?.action_item_id !== undefined) qs.set('action_item_id', String(params.action_item_id));
    if (params?.search) qs.set('search', params.search);
    return request<PersonalNote[]>(`/api/notes${qs.toString() ? `?${qs}` : ''}`);
  },
  createNote: (payload: { title?: string | null; content: string; action_item_id?: number | null }) =>
    request<PersonalNote>('/api/notes', { method: 'POST', body: JSON.stringify(payload) }),
  updateNote: (id: number, payload: { title?: string | null; content?: string }) =>
    request<PersonalNote>(`/api/notes/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  deleteNote: (id: number) => request<void>(`/api/notes/${id}`, { method: 'DELETE' }),

  // Analytics
  analytics: () => request<any>('/api/analytics'),
};
