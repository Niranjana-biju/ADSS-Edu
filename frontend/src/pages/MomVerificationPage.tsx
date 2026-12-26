import React, { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Download,
  Loader2,
  Plus,
  RefreshCw,
  Save,
  Trash2,
} from 'lucide-react';
import { api } from '../api/client';
import { LoadingState, StatusBadge, formatBytes, formatDate } from '../components/ui/Primitives';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import type {
  ActionItemStatus,
  DecisionStatus,
  ExtractedMeeting,
  IssuePriority,
  MomDetail,
  Thread,
} from '../types';

type RightTab = 'meta' | 'issues' | 'decisions' | 'actions' | 'references';

export function MomVerificationPage() {
  const { id } = useParams();
  const momId = Number(id);
  const { user } = useAuth();
  const isFaculty = user?.role === 'faculty';
  const toast = useToast();

  const [mom, setMom] = useState<MomDetail | null>(null);
  const [meetings, setMeetings] = useState<ExtractedMeeting[]>([]);
  const [threads, setThreads] = useState<Thread[]>([]);
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [rightTab, setRightTab] = useState<RightTab>('meta');
  const [showFullDoc, setShowFullDoc] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [retrying, setRetrying] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const [doc, th] = await Promise.all([api.getMom(momId), api.listThreads()]);
      setMom(doc);
      setThreads(th);
      setMeetings(
        doc.extracted_meetings.length > 0
          ? JSON.parse(JSON.stringify(doc.extracted_meetings))
          : [
              {
                sequence_index: 1,
                title: doc.title_hint || 'Meeting 1',
                attendees: [],
                issues_raised: [],
                discussion_points: [],
                concerns: [],
                proposed_solutions: [],
                decisions_taken: [],
                action_items: [],
                proposals_mentioned: [],
                policies_mentioned: [],
                extraction_warnings: [],
                source_excerpt: doc.raw_text || '',
              },
            ]
      );
      setSelectedIdx(0);
    } catch (err: any) {
      toast.push(err.message || 'Failed to load MOM document.', 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [momId]);

  // Poll live background extraction progress while job is queued/extracting
  useEffect(() => {
    if (!mom || (mom.job_status !== 'queued' && mom.job_status !== 'extracting')) return;
    const interval = setInterval(async () => {
      try {
        const js = await api.getMomJobStatus(momId);
        setMom((prev) => (prev ? { ...prev, ...js } : prev));
        if (js.job_status !== 'queued' && js.job_status !== 'extracting') {
          load();
        }
      } catch {
        // ignore transient poll error
      }
    }, 3500);
    return () => clearInterval(interval);
  }, [mom?.job_status, momId]);

  const active = meetings[selectedIdx];

  const updateActive = (patch: Partial<ExtractedMeeting>) => {
    setMeetings((prev) => prev.map((m, idx) => (idx === selectedIdx ? { ...m, ...patch } : m)));
  };

  const addNewMeeting = () => {
    const next: ExtractedMeeting = {
      sequence_index: meetings.length + 1,
      title: `Meeting ${meetings.length + 1}`,
      attendees: [],
      issues_raised: [],
      discussion_points: [],
      concerns: [],
      proposed_solutions: [],
      decisions_taken: [],
      action_items: [],
      proposals_mentioned: [],
      policies_mentioned: [],
      extraction_warnings: [],
      source_excerpt: mom?.raw_text || '',
    };
    setMeetings((prev) => [...prev, next]);
    setSelectedIdx(meetings.length);
  };

  const removeActiveMeeting = () => {
    if (meetings.length <= 1) return;
    if (!window.confirm(`Remove "${active.title}" from this verification batch?`)) return;
    setMeetings((prev) => prev.filter((_, i) => i !== selectedIdx));
    setSelectedIdx((i) => Math.max(0, i - 1));
  };

  const handleRetry = async () => {
    setRetrying(true);
    try {
      const updated = await api.retryExtraction(momId);
      setMom(updated);
      setMeetings(JSON.parse(JSON.stringify(updated.extracted_meetings)));
      setSelectedIdx(0);
      toast.push(
        updated.extraction_status === 'awaiting_verification'
          ? `Extraction succeeded: ${updated.meeting_count} meeting(s) detected.`
          : updated.extraction_error || 'Extraction retry completed.',
        updated.extraction_status === 'awaiting_verification' ? 'success' : 'info'
      );
    } catch (err: any) {
      toast.push(err.message || 'Retry failed.', 'error');
    } finally {
      setRetrying(false);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      const saved = await api.verifyMom(momId, meetings);
      setMom(saved);
      setMeetings(JSON.parse(JSON.stringify(saved.extracted_meetings)));
      toast.push('Verified MOM records saved to database and indexed for AI Assistant.', 'success');
    } catch (err: any) {
      toast.push(err.message || 'Failed to save verified records.', 'error');
    } finally {
      setSaving(false);
    }
  };

  if (loading || !mom || !active) return <LoadingState label="Loading document review workspace..." />;

  return (
    <div className="flex flex-col h-[calc(100vh-5.5rem)] min-h-[600px]">
      {/* Compact Header Bar */}
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3 border-b border-borderline pb-3">
        <div className="flex items-center gap-3 min-w-0">
          <Link to="/moms" className="rounded border border-borderline bg-white p-1.5 text-slate-500 hover:text-slate-900">
            <ArrowLeft className="h-4 w-4" />
          </Link>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h1 className="truncate text-base font-semibold text-slate-900">{mom.original_filename}</h1>
              <StatusBadge status={mom.extraction_status} />
            </div>
            <div className="text-xs text-slate-500 tabular-nums">
              {formatBytes(mom.file_size_bytes)} · {meetings.length} meeting{meetings.length !== 1 ? 's' : ''} detected · Uploaded{' '}
              {formatDate(mom.created_at)}
              {mom.verified_at ? ` · Verified ${formatDate(mom.verified_at)} by ${mom.verified_by_name}` : ''}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => api.downloadMomBlob(mom.id, mom.original_filename)}
            className="btn-secondary py-1.5 px-3 text-xs"
          >
            <Download className="h-3.5 w-3.5" /> Original File
          </button>
          {isFaculty && !mom.is_verified && (
            <button onClick={handleRetry} disabled={retrying || mom.job_status === 'queued' || mom.job_status === 'extracting'} className="btn-secondary py-1.5 px-3 text-xs">
              {retrying ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
              Retry Extraction
            </button>
          )}
          {isFaculty && (
            <button onClick={handleSave} disabled={saving || mom.job_status === 'queued' || mom.job_status === 'extracting'} className="btn-accent py-1.5 px-3.5 text-xs">
              {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
              {mom.is_verified ? 'Save Updates' : 'Verify & Save'}
            </button>
          )}
        </div>
      </div>

      {/* Live Background Extraction Progress Banner */}
      {(mom.job_status === 'queued' || mom.job_status === 'extracting') && (
        <div className="mb-3 rounded-2xl border border-[#C5D6DC] bg-[#EEF4F6] px-4 py-3 text-xs text-[#001625]">
          <div className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-2 font-medium">
              <Loader2 className="h-3.5 w-3.5 animate-spin text-[#1F4959]" />
              {mom.job_progress_message || 'Extraction running in the background...'}
            </span>
            <span className="tabular-nums font-semibold">
              Meeting {mom.job_current_meeting || 0} / {mom.job_total_meetings || meetings.length}
            </span>
          </div>
          <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-white">
            <div
              className="h-full rounded-full bg-[#1F4959] transition-all duration-500"
              style={{
                width: `${Math.max(
                  mom.job_total_meetings ? Math.round(((mom.job_current_meeting || 0) / mom.job_total_meetings) * 100) : 10,
                  10
                )}%`,
              }}
            />
          </div>
          <p className="mt-1.5 text-[11px] text-[#5C7C89]">
            You can navigate to other pages while extraction continues — progress is saved in PostgreSQL.
          </p>
        </div>
      )}

      {/* Status Banner */}
      {mom.extraction_error && (
        <div
          className={`mb-3 flex items-start gap-2 rounded-md border px-3.5 py-2.5 text-xs ${
            mom.extraction_status === 'failed'
              ? 'border-red-200 bg-red-50 text-red-900'
              : 'border-amber-200 bg-amber-50 text-amber-900'
          }`}
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <div className="flex-1">{mom.extraction_error}</div>
        </div>
      )}
      {mom.is_verified && !mom.extraction_error && (
        <div className="mb-3 flex items-center gap-2 rounded-md border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs text-emerald-900">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
          <span>
            Verified record saved. Issues, decisions, and action items are active and indexed for the AI Assistant.
            Policies are never created automatically from MOM text—submit a formal proposal for HOD approval.
          </span>
        </div>
      )}

      {/* Split-Screen Workspace */}
      <div className="grid flex-1 min-h-0 gap-4 lg:grid-cols-12">
        {/* LEFT PANE: Meeting Selector + Original Extracted Source Text */}
        <div className="flex min-h-0 flex-col overflow-hidden rounded-md border border-borderline bg-white lg:col-span-5">
          <div className="border-b border-borderline bg-slate-50 px-3 py-2.5">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-600">
                Detected Meetings ({meetings.length})
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  onClick={() => setShowFullDoc((v) => !v)}
                  className="rounded border border-borderline bg-white px-2 py-0.5 text-[11px] text-slate-600 hover:bg-slate-100"
                >
                  {showFullDoc ? 'Section excerpt' : 'Full document'}
                </button>
                <button
                  onClick={addNewMeeting}
                  className="inline-flex items-center gap-0.5 rounded border border-borderline bg-white px-2 py-0.5 text-[11px] font-medium text-navy-800 hover:bg-navy-50"
                >
                  <Plus className="h-3 w-3" /> Add
                </button>
              </div>
            </div>

            <div className="flex gap-1.5 overflow-x-auto pb-1">
              {meetings.map((m, idx) => (
                <button
                  key={idx}
                  onClick={() => setSelectedIdx(idx)}
                  className={`shrink-0 rounded border px-2.5 py-1 text-left text-xs transition max-w-[200px] truncate ${
                    idx === selectedIdx
                      ? 'border-navy-700 bg-navy-800 text-white font-medium'
                      : 'border-borderline bg-white text-slate-700 hover:bg-slate-100'
                  }`}
                >
                  {idx + 1}. {m.title || `Meeting ${idx + 1}`}
                </button>
              ))}
            </div>
          </div>

          <div className="flex-1 overflow-y-auto p-4 font-mono text-[11.5px] leading-relaxed text-slate-700 whitespace-pre-wrap bg-slate-50/40">
            {(showFullDoc ? mom.raw_text : active.source_excerpt || mom.raw_text) ||
              'No source text preview available.'}
          </div>
        </div>

        {/* RIGHT PANE: Editable Structured Extraction */}
        <div className="flex min-h-0 flex-col overflow-hidden rounded-md border border-borderline bg-white lg:col-span-7">
          {/* Underline tabs */}
          <div className="flex items-center justify-between border-b border-borderline px-4">
            <div className="flex gap-4 overflow-x-auto">
              {(
                [
                  ['meta', 'Meeting Info'],
                  ['issues', `Issues (${active.issues_raised.length})`],
                  ['decisions', `Decisions (${active.decisions_taken.length})`],
                  ['actions', `Actions (${active.action_items.length})`],
                  ['references', `Refs (${active.proposals_mentioned.length + active.policies_mentioned.length})`],
                ] as Array<[RightTab, string]>
              ).map(([tab, label]) => (
                <button
                  key={tab}
                  onClick={() => setRightTab(tab)}
                  className={`whitespace-nowrap border-b-2 py-3 text-xs font-medium transition ${
                    rightTab === tab
                      ? 'border-navy-800 text-navy-900'
                      : 'border-transparent text-slate-500 hover:text-slate-800'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
            {meetings.length > 1 && (
              <button
                onClick={removeActiveMeeting}
                className="shrink-0 text-[11px] text-red-600 hover:underline flex items-center gap-1 ml-2"
                title="Remove this meeting"
              >
                <Trash2 className="h-3 w-3" /> Remove
              </button>
            )}
          </div>

          <div className="flex-1 overflow-y-auto p-4 space-y-4">
            {active.extraction_warnings?.length > 0 && (
              <div className="rounded border border-amber-200 bg-amber-50/70 px-3 py-2 text-[11px] text-amber-900">
                {active.extraction_warnings.map((w, i) => (
                  <div key={i}>• {w}</div>
                ))}
              </div>
            )}

            {rightTab === 'meta' && (
              <div className="space-y-4">
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="sm:col-span-2">
                    <label className="label-text">Meeting Title *</label>
                    <input
                      className="input-field"
                      value={active.title}
                      onChange={(e) => updateActive({ title: e.target.value })}
                    />
                  </div>
                  <div>
                    <label className="label-text">Theme</label>
                    <input
                      className="input-field"
                      value={active.theme || ''}
                      onChange={(e) => updateActive({ theme: e.target.value || null })}
                      placeholder="Not specified"
                    />
                  </div>
                  <div>
                    <label className="label-text">Link to Thread</label>
                    <select
                      className="input-field"
                      value={active.thread_id || ''}
                      onChange={(e) =>
                        updateActive({ thread_id: e.target.value ? Number(e.target.value) : null })
                      }
                    >
                      <option value="">No linked thread</option>
                      {threads.map((t) => (
                        <option key={t.id} value={t.id}>
                          {t.code} — {t.title}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="label-text">Date (YYYY-MM-DD)</label>
                    <input
                      className="input-field"
                      value={active.meeting_date || ''}
                      onChange={(e) => updateActive({ meeting_date: e.target.value || null })}
                      placeholder="Not specified"
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <label className="label-text">Start Time</label>
                      <input
                        className="input-field"
                        value={active.start_time || ''}
                        onChange={(e) => updateActive({ start_time: e.target.value || null })}
                        placeholder="Not specified"
                      />
                    </div>
                    <div>
                      <label className="label-text">End Time</label>
                      <input
                        className="input-field"
                        value={active.end_time || ''}
                        onChange={(e) => updateActive({ end_time: e.target.value || null })}
                        placeholder="Not specified"
                      />
                    </div>
                  </div>
                  <div>
                    <label className="label-text">Venue</label>
                    <input
                      className="input-field"
                      value={active.venue || ''}
                      onChange={(e) => updateActive({ venue: e.target.value || null })}
                      placeholder="Not specified"
                    />
                  </div>
                  <div>
                    <label className="label-text">Chairperson</label>
                    <input
                      className="input-field"
                      value={active.chairperson || ''}
                      onChange={(e) => updateActive({ chairperson: e.target.value || null })}
                      placeholder="Not specified"
                    />
                  </div>
                </div>

                <div>
                  <label className="label-text">Meeting Summary</label>
                  <textarea
                    rows={3}
                    className="input-field"
                    value={active.summary || ''}
                    onChange={(e) => updateActive({ summary: e.target.value || null })}
                    placeholder="Concise factual summary (leave blank if not specified)"
                  />
                </div>

                {/* Attendees */}
                <div>
                  <div className="mb-1.5 flex items-center justify-between">
                    <span className="label-text mb-0">Attendees ({active.attendees.length})</span>
                    <button
                      type="button"
                      onClick={() =>
                        updateActive({
                          attendees: [...active.attendees, { name: '', role: '', attendance_status: 'Present' }],
                        })
                      }
                      className="text-xs font-medium text-navy-700 hover:underline inline-flex items-center gap-0.5"
                    >
                      <Plus className="h-3 w-3" /> Add attendee
                    </button>
                  </div>
                  <div className="space-y-1.5">
                    {active.attendees.map((att, idx) => (
                      <div key={idx} className="grid grid-cols-12 gap-2 items-center">
                        <input
                          className="input-field col-span-5 py-1.5 text-xs"
                          placeholder="Name"
                          value={att.name}
                          onChange={(e) => {
                            const next = [...active.attendees];
                            next[idx] = { ...next[idx], name: e.target.value };
                            updateActive({ attendees: next });
                          }}
                        />
                        <input
                          className="input-field col-span-6 py-1.5 text-xs"
                          placeholder="Role / designation"
                          value={att.role || ''}
                          onChange={(e) => {
                            const next = [...active.attendees];
                            next[idx] = { ...next[idx], role: e.target.value || null };
                            updateActive({ attendees: next });
                          }}
                        />
                        <button
                          type="button"
                          onClick={() =>
                            updateActive({ attendees: active.attendees.filter((_, i) => i !== idx) })
                          }
                          className="col-span-1 flex justify-center text-slate-400 hover:text-red-600"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Discussion points / concerns */}
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <label className="label-text">Discussion Points (one per line)</label>
                    <textarea
                      rows={3}
                      className="input-field text-xs"
                      value={active.discussion_points.join('\n')}
                      onChange={(e) =>
                        updateActive({
                          discussion_points: e.target.value.split('\n').filter((x) => x.trim().length > 0),
                        })
                      }
                    />
                  </div>
                  <div>
                    <label className="label-text">Concerns Raised (one per line)</label>
                    <textarea
                      rows={3}
                      className="input-field text-xs"
                      value={active.concerns.join('\n')}
                      onChange={(e) =>
                        updateActive({
                          concerns: e.target.value.split('\n').filter((x) => x.trim().length > 0),
                        })
                      }
                    />
                  </div>
                </div>
              </div>
            )}

            {rightTab === 'issues' && (
              <div className="space-y-3">
                <div className="flex justify-between items-center">
                  <p className="text-xs text-slate-500">
                    Verified issues will be added to Issue Tracking linked to this meeting.
                  </p>
                  <button
                    type="button"
                    onClick={() =>
                      updateActive({
                        issues_raised: [
                          ...active.issues_raised,
                          { title: '', description: '', responsible_person: null, priority: 'medium' },
                        ],
                      })
                    }
                    className="btn-secondary py-1 px-2.5 text-xs"
                  >
                    <Plus className="h-3 w-3" /> Add Issue
                  </button>
                </div>
                {active.issues_raised.map((iss, idx) => (
                  <div key={idx} className="rounded border border-borderline bg-slate-50/50 p-3 space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <input
                        className="input-field text-xs font-medium"
                        placeholder="Issue title"
                        value={iss.title}
                        onChange={(e) => {
                          const next = [...active.issues_raised];
                          next[idx] = { ...next[idx], title: e.target.value };
                          updateActive({ issues_raised: next });
                        }}
                      />
                      <button
                        type="button"
                        onClick={() =>
                          updateActive({ issues_raised: active.issues_raised.filter((_, i) => i !== idx) })
                        }
                        className="mt-1.5 text-slate-400 hover:text-red-600"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                    <textarea
                      rows={2}
                      className="input-field text-xs"
                      placeholder="Description"
                      value={iss.description}
                      onChange={(e) => {
                        const next = [...active.issues_raised];
                        next[idx] = { ...next[idx], description: e.target.value };
                        updateActive({ issues_raised: next });
                      }}
                    />
                    <div className="grid grid-cols-3 gap-2">
                      <input
                        className="input-field text-xs"
                        placeholder="Responsible person"
                        value={iss.responsible_person || ''}
                        onChange={(e) => {
                          const next = [...active.issues_raised];
                          next[idx] = { ...next[idx], responsible_person: e.target.value || null };
                          updateActive({ issues_raised: next });
                        }}
                      />
                      <select
                        className="input-field text-xs"
                        value={iss.priority}
                        onChange={(e) => {
                          const next = [...active.issues_raised];
                          next[idx] = { ...next[idx], priority: e.target.value as IssuePriority };
                          updateActive({ issues_raised: next });
                        }}
                      >
                        <option value="low">Low</option>
                        <option value="medium">Medium</option>
                        <option value="high">High</option>
                        <option value="critical">Critical</option>
                      </select>
                      <input
                        className="input-field text-xs"
                        placeholder="Source reference"
                        value={iss.source_reference || ''}
                        onChange={(e) => {
                          const next = [...active.issues_raised];
                          next[idx] = { ...next[idx], source_reference: e.target.value || null };
                          updateActive({ issues_raised: next });
                        }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            )}

            {rightTab === 'decisions' && (
              <div className="space-y-3">
                <div className="flex justify-between items-center">
                  <p className="text-xs text-slate-500">
                    Carefully distinguish <strong>suggestions</strong>, <strong>approval in principle</strong>, and finalized <strong>approved</strong> decisions.
                  </p>
                  <button
                    type="button"
                    onClick={() =>
                      updateActive({
                        decisions_taken: [
                          ...active.decisions_taken,
                          { title: '', details: '', decision_status: 'discussion' },
                        ],
                      })
                    }
                    className="btn-secondary py-1 px-2.5 text-xs shrink-0"
                  >
                    <Plus className="h-3 w-3" /> Add Decision
                  </button>
                </div>
                {active.decisions_taken.map((dec, idx) => (
                  <div key={idx} className="rounded border border-borderline bg-slate-50/50 p-3 space-y-2">
                    <div className="flex items-start gap-2">
                      <input
                        className="input-field text-xs font-medium flex-1"
                        placeholder="Decision / discussion item title"
                        value={dec.title}
                        onChange={(e) => {
                          const next = [...active.decisions_taken];
                          next[idx] = { ...next[idx], title: e.target.value };
                          updateActive({ decisions_taken: next });
                        }}
                      />
                      <select
                        className="input-field text-xs w-44"
                        value={dec.decision_status}
                        onChange={(e) => {
                          const next = [...active.decisions_taken];
                          next[idx] = { ...next[idx], decision_status: e.target.value as DecisionStatus };
                          updateActive({ decisions_taken: next });
                        }}
                      >
                        <option value="suggestion">Suggestion</option>
                        <option value="discussion">Discussion</option>
                        <option value="approved_in_principle">Approved in Principle</option>
                        <option value="approved">Approved</option>
                        <option value="deferred">Deferred</option>
                        <option value="rejected">Rejected</option>
                      </select>
                      <button
                        type="button"
                        onClick={() =>
                          updateActive({ decisions_taken: active.decisions_taken.filter((_, i) => i !== idx) })
                        }
                        className="mt-1.5 text-slate-400 hover:text-red-600"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                    <textarea
                      rows={2}
                      className="input-field text-xs"
                      placeholder="Details"
                      value={dec.details}
                      onChange={(e) => {
                        const next = [...active.decisions_taken];
                        next[idx] = { ...next[idx], details: e.target.value };
                        updateActive({ decisions_taken: next });
                      }}
                    />
                    <div className="grid grid-cols-2 gap-2">
                      <input
                        className="input-field text-xs"
                        placeholder="Effective date (if explicitly stated)"
                        value={dec.effective_date || ''}
                        onChange={(e) => {
                          const next = [...active.decisions_taken];
                          next[idx] = { ...next[idx], effective_date: e.target.value || null };
                          updateActive({ decisions_taken: next });
                        }}
                      />
                      <input
                        className="input-field text-xs"
                        placeholder="Source section reference"
                        value={dec.source_reference || ''}
                        onChange={(e) => {
                          const next = [...active.decisions_taken];
                          next[idx] = { ...next[idx], source_reference: e.target.value || null };
                          updateActive({ decisions_taken: next });
                        }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            )}

            {rightTab === 'actions' && (
              <div className="space-y-3">
                <div className="flex justify-between items-center">
                  <p className="text-xs text-slate-500">
                    Leave owner or deadline blank if not explicitly stated in the meeting record.
                  </p>
                  <button
                    type="button"
                    onClick={() =>
                      updateActive({
                        action_items: [
                          ...active.action_items,
                          { task_description: '', owner_name: null, due_date: null, status: 'not_started' },
                        ],
                      })
                    }
                    className="btn-secondary py-1 px-2.5 text-xs shrink-0"
                  >
                    <Plus className="h-3 w-3" /> Add Action Item
                  </button>
                </div>
                {active.action_items.map((ai, idx) => (
                  <div key={idx} className="rounded border border-borderline bg-slate-50/50 p-3 space-y-2">
                    <div className="flex items-start gap-2">
                      <textarea
                        rows={2}
                        className="input-field text-xs flex-1"
                        placeholder="Task description"
                        value={ai.task_description}
                        onChange={(e) => {
                          const next = [...active.action_items];
                          next[idx] = { ...next[idx], task_description: e.target.value };
                          updateActive({ action_items: next });
                        }}
                      />
                      <button
                        type="button"
                        onClick={() =>
                          updateActive({ action_items: active.action_items.filter((_, i) => i !== idx) })
                        }
                        className="mt-1.5 text-slate-400 hover:text-red-600"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                    <div className="grid grid-cols-3 gap-2">
                      <input
                        className="input-field text-xs"
                        placeholder="Owner / team"
                        value={ai.owner_name || ''}
                        onChange={(e) => {
                          const next = [...active.action_items];
                          next[idx] = { ...next[idx], owner_name: e.target.value || null };
                          updateActive({ action_items: next });
                        }}
                      />
                      <input
                        className="input-field text-xs"
                        placeholder="Deadline (YYYY-MM-DD)"
                        value={ai.due_date || ''}
                        onChange={(e) => {
                          const next = [...active.action_items];
                          next[idx] = { ...next[idx], due_date: e.target.value || null };
                          updateActive({ action_items: next });
                        }}
                      />
                      <select
                        className="input-field text-xs"
                        value={ai.status}
                        onChange={(e) => {
                          const next = [...active.action_items];
                          next[idx] = { ...next[idx], status: e.target.value as ActionItemStatus };
                          updateActive({ action_items: next });
                        }}
                      >
                        <option value="not_started">Not Started</option>
                        <option value="in_progress">In Progress</option>
                        <option value="blocked">Blocked</option>
                        <option value="completed">Completed</option>
                      </select>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {rightTab === 'references' && (
              <div className="space-y-4">
                <div className="rounded border border-navy-200 bg-navy-50/60 px-3 py-2 text-xs text-navy-900">
                  Proposal and policy mentions extracted from MOM text are saved strictly as <strong>references</strong>.
                  Approved policies can only be created when the HOD formally approves a submitted proposal.
                </div>

                <div>
                  <div className="mb-1.5 flex items-center justify-between">
                    <span className="label-text mb-0">Proposals Mentioned ({active.proposals_mentioned.length})</span>
                    <button
                      type="button"
                      onClick={() =>
                        updateActive({
                          proposals_mentioned: [...active.proposals_mentioned, { title: '', status: 'mentioned' }],
                        })
                      }
                      className="text-xs font-medium text-navy-700 hover:underline inline-flex items-center gap-0.5"
                    >
                      <Plus className="h-3 w-3" /> Add
                    </button>
                  </div>
                  <div className="space-y-2">
                    {active.proposals_mentioned.map((r, idx) => (
                      <div key={idx} className="grid grid-cols-12 gap-2">
                        <input
                          className="input-field col-span-7 text-xs"
                          placeholder="Proposal reference title"
                          value={r.title}
                          onChange={(e) => {
                            const next = [...active.proposals_mentioned];
                            next[idx] = { ...next[idx], title: e.target.value };
                            updateActive({ proposals_mentioned: next });
                          }}
                        />
                        <input
                          className="input-field col-span-4 text-xs"
                          placeholder="Status"
                          value={r.status || ''}
                          onChange={(e) => {
                            const next = [...active.proposals_mentioned];
                            next[idx] = { ...next[idx], status: e.target.value || null };
                            updateActive({ proposals_mentioned: next });
                          }}
                        />
                        <button
                          type="button"
                          onClick={() =>
                            updateActive({
                              proposals_mentioned: active.proposals_mentioned.filter((_, i) => i !== idx),
                            })
                          }
                          className="col-span-1 flex justify-center items-center text-slate-400 hover:text-red-600"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                </div>

                <div>
                  <div className="mb-1.5 flex items-center justify-between">
                    <span className="label-text mb-0">Policies Mentioned ({active.policies_mentioned.length})</span>
                    <button
                      type="button"
                      onClick={() =>
                        updateActive({
                          policies_mentioned: [...active.policies_mentioned, { title: '', status: 'referenced' }],
                        })
                      }
                      className="text-xs font-medium text-navy-700 hover:underline inline-flex items-center gap-0.5"
                    >
                      <Plus className="h-3 w-3" /> Add
                    </button>
                  </div>
                  <div className="space-y-2">
                    {active.policies_mentioned.map((r, idx) => (
                      <div key={idx} className="grid grid-cols-12 gap-2">
                        <input
                          className="input-field col-span-7 text-xs"
                          placeholder="Policy reference title"
                          value={r.title}
                          onChange={(e) => {
                            const next = [...active.policies_mentioned];
                            next[idx] = { ...next[idx], title: e.target.value };
                            updateActive({ policies_mentioned: next });
                          }}
                        />
                        <input
                          className="input-field col-span-4 text-xs"
                          placeholder="Status"
                          value={r.status || ''}
                          onChange={(e) => {
                            const next = [...active.policies_mentioned];
                            next[idx] = { ...next[idx], status: e.target.value || null };
                            updateActive({ policies_mentioned: next });
                          }}
                        />
                        <button
                          type="button"
                          onClick={() =>
                            updateActive({
                              policies_mentioned: active.policies_mentioned.filter((_, i) => i !== idx),
                            })
                          }
                          className="col-span-1 flex justify-center items-center text-slate-400 hover:text-red-600"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
