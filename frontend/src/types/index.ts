export type UserRole = 'faculty' | 'hod';
export type ThreadStatus = 'open' | 'closed';
export type ExtractionStatus =
  | 'uploaded'
  | 'processing'
  | 'awaiting_verification'
  | 'verified'
  | 'failed'
  | 'manual_entry';
export type IssuePriority = 'low' | 'medium' | 'high' | 'critical';
export type IssueStatus = 'open' | 'in_review' | 'in_progress' | 'resolved' | 'closed';
export type DecisionStatus =
  | 'suggestion'
  | 'discussion'
  | 'approved_in_principle'
  | 'approved'
  | 'deferred'
  | 'rejected';
export type ActionItemStatus = 'not_started' | 'in_progress' | 'completed' | 'blocked' | 'pending' | 'overdue' | 'cancelled';
export type ProposalStatus = 'draft' | 'submitted' | 'changes_requested' | 'approved' | 'rejected';
export type ReviewAction = 'approve' | 'reject' | 'request_changes';

export interface User {
  id: number;
  full_name: string;
  email: string;
  role: UserRole;
  designation?: string | null;
  college_name?: string | null;
  department_id: number;
  department_name?: string | null;
}

export interface DemoAccount {
  label: string;
  role: UserRole;
  email: string;
  password: string;
  full_name: string;
  designation?: string | null;
}

export interface ExtractedAttendee {
  name: string;
  role?: string | null;
  attendance_status?: string | null;
}

export interface ExtractedIssue {
  title: string;
  description: string;
  responsible_person?: string | null;
  priority: IssuePriority;
  source_reference?: string | null;
}

export interface ExtractedDecision {
  title: string;
  details: string;
  decision_status: DecisionStatus;
  effective_date?: string | null;
  source_reference?: string | null;
}

export interface ExtractedActionItem {
  task_description: string;
  owner_name?: string | null;
  due_date?: string | null;
  related_issue?: string | null;
  status: ActionItemStatus;
  source_reference?: string | null;
}

export interface ExtractedReference {
  title: string;
  description?: string | null;
  status?: string | null;
  effective_date?: string | null;
  source_reference?: string | null;
}

export interface ExtractedMeeting {
  sequence_index: number;
  title: string;
  theme?: string | null;
  meeting_date?: string | null;
  start_time?: string | null;
  end_time?: string | null;
  venue?: string | null;
  chairperson?: string | null;
  attendees: ExtractedAttendee[];
  summary?: string | null;
  issues_raised: ExtractedIssue[];
  discussion_points: string[];
  concerns: string[];
  proposed_solutions: string[];
  decisions_taken: ExtractedDecision[];
  action_items: ExtractedActionItem[];
  proposals_mentioned: ExtractedReference[];
  policies_mentioned: ExtractedReference[];
  source_excerpt?: string | null;
  suggested_thread_title?: string | null;
  extraction_warnings: string[];
  thread_id?: number | null;
}

export interface MomListItem {
  id: number;
  original_filename: string;
  file_ext: string;
  file_size_bytes: number;
  title_hint?: string | null;
  extraction_status: ExtractionStatus;
  extraction_error?: string | null;
  extraction_model?: string | null;
  meeting_count: number;
  is_verified: boolean;
  uploaded_by_name?: string | null;
  verified_by_name?: string | null;
  meeting_titles: string[];
  meeting_dates: Array<string | null>;
  job_status?: string;
  job_current_meeting?: number;
  job_total_meetings?: number;
  job_current_label?: string | null;
  job_progress_message?: string | null;
  job_started_at?: string | null;
  job_completed_at?: string | null;
  created_at: string;
  verified_at?: string | null;
}

export interface MomJobStatus {
  id: number;
  original_filename: string;
  extraction_status: ExtractionStatus;
  extraction_error?: string | null;
  is_verified: boolean;
  job_status: string;
  job_current_meeting: number;
  job_total_meetings: number;
  job_current_label?: string | null;
  job_progress_message?: string | null;
  job_started_at?: string | null;
  job_completed_at?: string | null;
}

export interface PersonalNote {
  id: number;
  owner_id: number;
  action_item_id?: number | null;
  action_item_title?: string | null;
  title?: string | null;
  content: string;
  created_at: string;
  updated_at: string;
}

export interface MomDetail extends MomListItem {
  raw_text?: string | null;
  page_count?: number | null;
  file_hash: string;
  extracted_meetings: ExtractedMeeting[];
  saved_meeting_ids: number[];
}

export interface MeetingSummary {
  id: number;
  mom_document_id: number;
  mom_filename?: string | null;
  thread_id?: number | null;
  thread_title?: string | null;
  title: string;
  theme?: string | null;
  meeting_date?: string | null;
  venue?: string | null;
  chairperson?: string | null;
  summary?: string | null;
  issues_count: number;
  decisions_count: number;
  action_items_count: number;
}

export interface Thread {
  id: number;
  code: string;
  title: string;
  description?: string | null;
  category?: string | null;
  status: ThreadStatus;
  created_by_name?: string | null;
  meetings_count: number;
  issues_count: number;
  proposals_count: number;
  policies_count: number;
  created_at: string;
  updated_at: string;
  closed_at?: string | null;
}

export interface ThreadDetail extends Thread {
  timeline: Array<{
    event_type: string;
    event_id: number;
    title: string;
    subtitle?: string | null;
    status?: string | null;
    timestamp: string;
    reference_code?: string | null;
  }>;
  meetings: Array<{ id: number; mom_document_id: number; title: string; meeting_date?: string | null; venue?: string | null; chairperson?: string | null }>;
  issues: Array<{ id: number; issue_code: string; title: string; status: string; priority: string; responsible_person?: string | null }>;
  proposals: Array<{ id: number; proposal_code: string; title: string; status: string; latest_remarks?: string | null }>;
  policies: Array<{ id: number; policy_code: string; title: string; approved_at: string; approved_by_name?: string | null }>;
}

export interface Issue {
  id: number;
  issue_code: string;
  title: string;
  description: string;
  thread_id?: number | null;
  thread_title?: string | null;
  meeting_id?: number | null;
  meeting_title?: string | null;
  responsible_person?: string | null;
  priority: IssuePriority;
  status: IssueStatus;
  source_reference?: string | null;
  is_from_mom: boolean;
  created_by_name?: string | null;
  proposal_count: number;
  can_edit?: boolean;
  created_at: string;
  updated_at: string;
}

export interface IssueDetail extends Issue {
  mom_document_id?: number | null;
  linked_proposals: Array<{ id: number; proposal_code: string; title: string; status: string; submitted_at?: string | null }>;
  linked_action_items: Array<{ id: number; task_description: string; owner_name?: string | null; status: string; due_date?: string | null }>;
  history: Array<{ id: number; event_type: string; title: string; description: string; actor_name?: string | null; event_date: string }>;
}

export interface ActionItemHistory {
  id: number;
  event_type: string;
  changed_by_name: string;
  previous_status?: string | null;
  new_status?: string | null;
  previous_owner?: string | null;
  new_owner?: string | null;
  notes?: string | null;
  created_at: string;
}

export interface ActionItem {
  id: number;
  task_description: string;
  owner_name?: string | null;
  owner_user_id?: number | null;
  priority: IssuePriority;
  due_date?: string | null;
  due_date_text?: string | null;
  status: ActionItemStatus;
  is_overdue: boolean;
  can_edit: boolean;
  can_reassign: boolean;
  progress_notes?: string | null;
  meeting_id?: number | null;
  meeting_title?: string | null;
  issue_id?: number | null;
  issue_code?: string | null;
  thread_id?: number | null;
  thread_title?: string | null;
  source_reference?: string | null;
  completed_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ActionItemDetail extends ActionItem {
  history: ActionItemHistory[];
}

export interface PaginatedResult<T> {
  items: T[];
  total: number;
}

export interface Proposal {
  id: number;
  proposal_code: string;
  issue_id: number;
  issue_code?: string | null;
  issue_title?: string | null;
  thread_id?: number | null;
  thread_title?: string | null;
  supporting_meeting_id?: number | null;
  supporting_meeting_title?: string | null;
  supporting_mom_id?: number | null;
  title: string;
  description: string;
  proposed_solution: string;
  expected_impact?: string | null;
  status: ProposalStatus;
  revision_number: number;
  latest_remarks?: string | null;
  submitted_by_id: number;
  submitted_by_name?: string | null;
  submitted_at?: string | null;
  reviewed_by_name?: string | null;
  reviewed_at?: string | null;
  policy_id?: number | null;
  policy_code?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProposalDetail extends Proposal {
  issue_details?: {
    id: number;
    issue_code: string;
    title: string;
    description: string;
    priority: string;
    status: string;
    responsible_person?: string | null;
    source_reference?: string | null;
  } | null;
  meeting_details?: {
    id: number;
    mom_document_id: number;
    mom_filename?: string | null;
    title: string;
    theme?: string | null;
    meeting_date?: string | null;
    venue?: string | null;
    chairperson?: string | null;
    summary?: string | null;
    source_excerpt?: string | null;
    decisions: Array<{ id: number; title: string; details: string; decision_status: string }>;
  } | null;
  reviews: Array<{
    id: number;
    action: ReviewAction;
    remarks?: string | null;
    previous_status: ProposalStatus;
    new_status: ProposalStatus;
    revision_number: number;
    reviewer_name?: string | null;
    created_at: string;
  }>;
}

export interface Policy {
  id: number;
  policy_code: string;
  proposal_id: number;
  proposal_code?: string | null;
  proposal_title?: string | null;
  issue_id: number;
  issue_code?: string | null;
  issue_title?: string | null;
  thread_id?: number | null;
  thread_title?: string | null;
  source_meeting_id?: number | null;
  source_meeting_title?: string | null;
  title: string;
  summary: string;
  approved_solution: string;
  approved_by_name?: string | null;
  approval_remarks?: string | null;
  approved_at: string;
  effective_date?: string | null;
  is_active: boolean;
}

export interface DecisionHistoryItem {
  id: number;
  event_type: string;
  title: string;
  description: string;
  actor_name?: string | null;
  thread_id?: number | null;
  meeting_id?: number | null;
  issue_id?: number | null;
  proposal_id?: number | null;
  policy_id?: number | null;
  event_date: string;
}

export interface AssistantSource {
  source_type: string;
  source_id: number;
  source_title: string;
  meeting_id?: number | null;
  meeting_title?: string | null;
  meeting_date?: string | null;
  excerpt: string;
  relevance_score: number;
}

export interface AssistantResponse {
  question: string;
  answer: string;
  sources: AssistantSource[];
  retrieval_mode: string;
  model_used?: string | null;
  grounded: boolean;
  cached?: boolean;
  elapsed_ms?: number | null;
  warning?: string | null;
  conversation_id?: number | null;
  conversation_title?: string | null;
  user_message_id?: number | null;
  assistant_message_id?: number | null;
}

export interface AssistantConversationSummary {
  id: number;
  title: string;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface AssistantMessageRecord {
  id: number;
  conversation_id: number;
  role: 'user' | 'assistant';
  content: string;
  source_references: AssistantSource[];
  retrieval_mode?: string | null;
  model_used?: string | null;
  cached?: boolean;
  elapsed_ms?: number | null;
  warning?: string | null;
  created_at: string;
}

export interface AssistantConversationDetail extends AssistantConversationSummary {
  messages: AssistantMessageRecord[];
}

export interface OllamaStatus {
  available: boolean;
  base_url: string;
  configured_model: string;
  configured_embed_model: string;
  model_installed: boolean;
  embed_model_installed: boolean;
  available_models: string[];
  pgvector_enabled?: boolean;
  rag_backend?: string;
  indexed_chunks: number;
  embedded_chunks?: number;
  message: string;
}
