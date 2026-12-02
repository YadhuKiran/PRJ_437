/* Shared domain types (mirror backend contracts — do not drift). */
export type RiskLevel = 'LOW' | 'MEDIUM' | 'HIGH';

export interface ReportItem {
  id: number;
  case_id: string;
  reporter_type: string;
  location: string;
  incident_date: string;
  status: string;
  created_at: string;
  risk_score?: number | null;
  risk_level?: RiskLevel | null;
  assigned_to?: string | null;
  assigned_to_id?: number | null;
  assigned_at?: string | null;
  first_response_at?: string | null;
  sla_due_at?: string | null;
  is_overdue?: boolean;
  closed_reason?: string | null;
  closed_at?: string | null;
  final_level?: RiskLevel | null;
  needs_review?: boolean;
  jev_urgency?: string | null;
  jev_pathway?: string | null;
  follow_up_at?: string | null;
  reporter_updated?: boolean;
  message_attention?: boolean;
  priority_score?: number;
  priority_reasons?: string[];
  analysis_stale?: boolean;
}

export interface CaseTaskItem {
  id: number;
  report_id: number;
  title: string;
  status: 'todo' | 'done' | 'skipped';
  due_at?: string | null;
  completed_by?: number | null;
  completed_at?: string | null;
  created_by?: number | null;
  created_at: string;
}

export interface ConsentItem {
  id: number;
  report_id: number;
  scope: 'police' | 'shelter' | 'legal' | 'medical' | 'other';
  status: 'granted' | 'declined' | 'not_asked';
  note: string;
  recorded_by: number;
  recorded_at: string;
}

export interface InfoRequestItem {
  id: number;
  report_id: number;
  requested_fields: string[];
  message: string;
  status: 'open' | 'answered' | 'cancelled';
  requested_by: number;
  created_at: string;
  answered_at?: string | null;
}

export interface RevisionItem {
  id: number;
  report_id: number;
  changed_fields: string[];
  old_values: Record<string, unknown>;
  new_values: Record<string, unknown>;
  created_at: string;
}

export interface ReportFieldItem {
  id: number;
  report_id: number;
  field: string;
  value: string;
  confidence: number;
  source: 'local_rules' | 'jev' | 'reporter' | 'staff';
  status: 'proposed' | 'confirmed' | 'edited' | 'rejected';
  char_start?: number | null;
  char_end?: number | null;
  created_at: string;
  updated_at: string;
}

export interface StaffMember {
  id: number;
  username: string;
  role: string;
  open_case_count: number;
}

export interface CaseNoteItem {
  id: number;
  report_id: number;
  author_id: number;
  author: string;
  body: string;
  created_at: string;
}

export interface ReferralItem {
  id: number;
  report_id: number;
  type: string;
  organization: string;
  status: string;
  notes: string;
  created_by: number;
  created_at: string;
  updated_at: string;
}

export interface CaseMessageItem {
  id: number;
  report_id: number;
  sender: string;
  message_type?: string;
  body: string;
  triage_urgency?: string | null;
  triage_source?: string | null;
  triage_confidence?: number | null;
  triage_flags?: Record<string, number>;
  created_at: string;
  read_at?: string | null;
}

export interface CaseLinkItem {
  id: number;
  other_report_id: number;
  other_case_id: string;
  other_band: string;
  other_status: string;
  other_owner: string | null;
  source: string;
  probability: number;
  status: 'suggested' | 'confirmed' | 'dismissed';
  created_at: string;
}

export interface CaseEventItem {
  id: number;
  report_id: number;
  actor_id: number | null;
  actor: string | null;
  event_type: string;
  meta: Record<string, unknown>;
  created_at: string;
}

export interface Analysis {
  report_id: number;
  case_id: string;
  risk_score: number | null;
  risk_level: RiskLevel | 'UNAVAILABLE' | null;
  abuse_types: string[];
  threat_detected: boolean | null;
  weapon_mentioned: boolean | null;
  stalking_detected: boolean | null;
  immediate_danger: boolean | null;
  recurring_incident: boolean | null;
  key_indicators: string[];
  ai_summary: string | null;
  ai_available: boolean;
  reasons: string[];
  ai_generated_at: string | null;
  jev_answers?: Record<string, { type: string; answer: unknown; probabilities?: Record<string, number>; confidence?: number | null }>;
  jev_model?: string | null;
  jev_source?: 'live' | 'offline' | 'unavailable';
  jev_latency_ms?: number | null;
  needs_review?: boolean;
  review_reasons?: string[];
  attention_flag?: boolean;
  pii_redacted?: boolean;
  stale?: boolean;
  input_sha256?: string | null;
  redaction_counts?: Record<string, number>;
  rules_version?: string | null;
  thresholds?: Record<string, number>;
  trace?: { step: string; source: string; detail: string; model?: string; latency_ms?: number }[];
  human_override: RiskLevel | null;
  override_reason: string | null;
  override_by: number | null;
  override_at: string | null;
}

export interface AuditEvent {
  id: number;
  actor_id: number | null;
  actor_role: string | null;
  action: string;
  report_id: number | null;
  details: Record<string, unknown>;
  timestamp: string;
}

export type PublicView = 'home' | 'report' | 'track' | 'resources' | 'privacy';
export type StaffView = 'dashboard' | 'cases' | 'team' | 'insights' | 'evaluation' | 'inspector' | 'audit' | 'resources' | 'security';

export interface PagedReports {
  items: ReportItem[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface AiStatus {
  provider: string;
  model: string;
  model_snapshot?: string;
  min_confidence?: number;
  jev_configured: boolean;
  jev_host: string;
  privacy_mode?: string;
  key_hint: string;
  offline_safe: boolean;
  note: string;
}
