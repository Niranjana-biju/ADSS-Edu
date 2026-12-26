import React, { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { CheckCircle2, ClipboardCheck, RotateCcw, XCircle, AlertCircle } from 'lucide-react';
import { api } from '../api/client';
import { EmptyState, LoadingState, PageHeader, StatusBadge, formatDate } from '../components/ui/Primitives';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import type { Proposal, ProposalDetail, ReviewAction } from '../types';

export function HodReviewPage() {
  const { user } = useAuth();
  const toast = useToast();
  const [searchParams, setSearchParams] = useSearchParams();

  const [queue, setQueue] = useState<Proposal[]>([]);
  const [selected, setSelected] = useState<ProposalDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [remarks, setRemarks] = useState('');
  const [effectiveDate, setEffectiveDate] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const loadQueue = async () => {
    setLoading(true);
    try {
      const all = await api.listProposals();
      const sorted = all.sort((a, b) => {
        if (a.status === 'submitted' && b.status !== 'submitted') return -1;
        if (b.status === 'submitted' && a.status !== 'submitted') return 1;
        return new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime();
      });
      setQueue(sorted);
      const paramId = Number(searchParams.get('proposal'));
      const targetId = paramId || sorted[0]?.id;
      if (targetId) {
        const det = await api.getProposal(targetId);
        setSelected(det);
      } else {
        setSelected(null);
      }
    } catch (err: any) {
      toast.push(err.message, 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadQueue();
  }, []);

  const selectProposal = async (id: number) => {
    setRemarks('');
    setEffectiveDate('');
    searchParams.set('proposal', String(id));
    setSearchParams(searchParams, { replace: true });
    try {
      setSelected(await api.getProposal(id));
    } catch (err: any) {
      toast.push(err.message, 'error');
    }
  };

  const handleAction = async (action: ReviewAction) => {
    if (!selected) return;
    if ((action === 'reject' || action === 'request_changes') && !remarks.trim()) {
      toast.push('Remarks are mandatory when rejecting or requesting changes.', 'error');
      return;
    }
    setSubmitting(true);
    try {
      const updated = await api.reviewProposal(selected.id, {
        action,
        remarks: remarks.trim() || undefined,
        effective_date: action === 'approve' && effectiveDate ? effectiveDate : undefined,
      });
      setSelected(updated);
      setRemarks('');
      setEffectiveDate('');
      toast.push(
        action === 'approve'
          ? `Proposal approved and recorded as Policy ${updated.policy_code}.`
          : action === 'reject'
          ? 'Proposal rejected.'
          : 'Changes requested and sent back to faculty.',
        'success'
      );
      const refreshed = await api.listProposals();
      setQueue(
        refreshed.sort((a, b) => {
          if (a.status === 'submitted' && b.status !== 'submitted') return -1;
          if (b.status === 'submitted' && a.status !== 'submitted') return 1;
          return 0;
        })
      );
    } catch (err: any) {
      toast.push(err.message, 'error');
    } finally {
      setSubmitting(false);
    }
  };

  if (user?.role !== 'hod') {
    return (
      <div className="panel p-8 text-center">
        <AlertCircle className="mx-auto mb-2 h-7 w-7 text-amber-600" />
        <h2 className="text-sm font-semibold text-slate-900">HOD Authorization Required</h2>
        <p className="mt-1 text-xs text-slate-500">
          Only the Head of Department can access the proposal review and final approval queue.
        </p>
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        title="HOD Proposal Review"
        subtitle="Review submitted proposals alongside their linked issue and supporting MOM. AI never makes approval decisions."
      />

      {loading ? (
        <LoadingState />
      ) : queue.length === 0 ? (
        <div className="panel">
          <EmptyState icon={<ClipboardCheck className="h-8 w-8" />} title="No proposals submitted yet" />
        </div>
      ) : (
        <div className="grid gap-5 lg:grid-cols-12">
          {/* Left Queue */}
          <div className="panel overflow-hidden lg:col-span-4 max-h-[75vh] flex flex-col">
            <div className="border-b border-borderline bg-slate-50 px-4 py-2.5 text-xs font-semibold uppercase tracking-wide text-slate-600">
              Proposals ({queue.length})
            </div>
            <div className="divide-y divide-slate-100 overflow-y-auto">
              {queue.map((p) => (
                <button
                  key={p.id}
                  onClick={() => selectProposal(p.id)}
                  className={`block w-full px-4 py-3 text-left transition ${
                    selected?.id === p.id ? 'bg-navy-50 border-l-2 border-navy-800' : 'hover:bg-slate-50'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11px] font-medium text-slate-500">{p.proposal_code}</span>
                    <StatusBadge status={p.status} />
                  </div>
                  <div className="mt-1 text-sm font-medium text-slate-900 line-clamp-2">{p.title}</div>
                  <div className="mt-1 text-[11px] text-slate-500">
                    {p.submitted_by_name} · Rev {p.revision_number}
                  </div>
                </button>
              ))}
            </div>
          </div>

          {/* Right Review Workspace */}
          <div className="space-y-4 lg:col-span-8">
            {selected && (
              <>
                <div className="panel p-5 space-y-4">
                  <div className="flex flex-wrap items-start justify-between gap-3 border-b border-borderline pb-3">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-xs font-medium text-slate-500">{selected.proposal_code}</span>
                        <StatusBadge status={selected.status} />
                        {selected.policy_code && (
                          <span className="rounded bg-emerald-50 border border-emerald-200 px-2 py-0.5 text-[11px] font-medium text-emerald-800">
                            Policy: {selected.policy_code}
                          </span>
                        )}
                      </div>
                      <h2 className="mt-1 text-base font-semibold text-slate-900">{selected.title}</h2>
                      <p className="mt-0.5 text-xs text-slate-500">
                        Submitted by {selected.submitted_by_name} · Revision {selected.revision_number} ·{' '}
                        {formatDate(selected.submitted_at || selected.created_at)}
                      </p>
                    </div>
                  </div>

                  <div>
                    <h3 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Description</h3>
                    <p className="mt-1 text-sm text-slate-700 leading-relaxed">{selected.description}</p>
                  </div>
                  <div>
                    <h3 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Proposed Solution</h3>
                    <p className="mt-1 text-sm text-slate-800 leading-relaxed bg-slate-50 border border-borderline rounded p-3">
                      {selected.proposed_solution}
                    </p>
                  </div>
                  {selected.expected_impact && (
                    <div>
                      <h3 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Expected Impact</h3>
                      <p className="mt-1 text-sm text-slate-700">{selected.expected_impact}</p>
                    </div>
                  )}
                </div>

                {/* Linked Issue & Supporting MOM side by side */}
                <div className="grid gap-4 md:grid-cols-2">
                  <div className="panel p-4">
                    <h3 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 mb-2">
                      Linked Issue
                    </h3>
                    {selected.issue_details ? (
                      <div className="space-y-1.5 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono font-medium text-slate-600">{selected.issue_details.issue_code}</span>
                          <StatusBadge status={selected.issue_details.priority} />
                        </div>
                        <div className="font-medium text-slate-900">{selected.issue_details.title}</div>
                        <p className="text-slate-600">{selected.issue_details.description}</p>
                        <div className="text-slate-500 pt-1">
                          Owner: {selected.issue_details.responsible_person || 'Not assigned'}
                        </div>
                      </div>
                    ) : (
                      <p className="text-xs text-slate-400">No linked issue details.</p>
                    )}
                  </div>

                  <div className="panel p-4">
                    <div className="flex items-center justify-between mb-2">
                      <h3 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                        Supporting MOM
                      </h3>
                      {selected.meeting_details && (
                        <Link
                          to={`/moms/${selected.meeting_details.mom_document_id}`}
                          className="text-[11px] font-medium text-navy-700 hover:underline"
                        >
                          Open MOM
                        </Link>
                      )}
                    </div>
                    {selected.meeting_details ? (
                      <div className="space-y-1.5 text-xs">
                        <div className="font-medium text-slate-900">{selected.meeting_details.title}</div>
                        <div className="text-slate-500 tabular-nums">
                          {selected.meeting_details.meeting_date || 'Undated'} · {selected.meeting_details.venue || 'Venue not specified'}
                        </div>
                        {selected.meeting_details.summary && (
                          <p className="text-slate-600 line-clamp-4">{selected.meeting_details.summary}</p>
                        )}
                      </div>
                    ) : (
                      <p className="text-xs text-slate-400">No supporting meeting attached.</p>
                    )}
                  </div>
                </div>

                {/* Action Panel */}
                {selected.status === 'submitted' && (
                  <div className="panel p-5 space-y-3 border-navy-200">
                    <h3 className="text-sm font-semibold text-slate-900">Record HOD Review Decision</h3>
                    <div>
                      <label className="label-text">
                        Review Remarks (required for Rejection and Change Requests)
                      </label>
                      <textarea
                        rows={3}
                        className="input-field"
                        value={remarks}
                        onChange={(e) => setRemarks(e.target.value)}
                        placeholder="Add rationale, conditions, or required revisions..."
                      />
                    </div>
                    <div className="max-w-xs">
                      <label className="label-text">Effective Date (optional, for approval)</label>
                      <input
                        type="date"
                        className="input-field"
                        value={effectiveDate}
                        onChange={(e) => setEffectiveDate(e.target.value)}
                      />
                    </div>
                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      <button
                        onClick={() => handleAction('approve')}
                        disabled={submitting}
                        className="inline-flex items-center gap-1.5 rounded-md bg-emerald-700 px-4 py-2 text-sm font-medium text-white transition hover:bg-emerald-800 disabled:opacity-50"
                      >
                        <CheckCircle2 className="h-4 w-4" /> Approve & Create Policy
                      </button>
                      <button
                        onClick={() => handleAction('request_changes')}
                        disabled={submitting}
                        className="btn-secondary text-amber-800 border-amber-300 hover:bg-amber-50"
                      >
                        <RotateCcw className="h-4 w-4" /> Request Changes
                      </button>
                      <button
                        onClick={() => handleAction('reject')}
                        disabled={submitting}
                        className="btn-danger"
                      >
                        <XCircle className="h-4 w-4" /> Reject
                      </button>
                    </div>
                  </div>
                )}

                {/* Review History */}
                {selected.reviews.length > 0 && (
                  <div className="panel overflow-hidden">
                    <div className="border-b border-borderline px-4 py-2.5 text-xs font-semibold uppercase tracking-wide text-slate-600">
                      Review History
                    </div>
                    <div className="divide-y divide-slate-100">
                      {selected.reviews.map((r) => (
                        <div key={r.id} className="px-4 py-3 text-xs">
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-2">
                              <span className="font-medium text-slate-900">{r.reviewer_name}</span>
                              <StatusBadge status={r.new_status} />
                              <span className="text-slate-400">Rev {r.revision_number}</span>
                            </div>
                            <span className="text-slate-400 tabular-nums">{formatDate(r.created_at)}</span>
                          </div>
                          {r.remarks && <p className="mt-1 text-slate-700">{r.remarks}</p>}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
