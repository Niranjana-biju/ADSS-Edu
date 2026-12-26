import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Edit3, Eye, Plus, ScrollText, Search, Send } from 'lucide-react';
import { api } from '../api/client';
import {
  Drawer,
  EmptyState,
  LoadingState,
  Modal,
  PageHeader,
  Pagination,
  SkeletonRows,
  StatusBadge,
  formatDate,
} from '../components/ui/Primitives';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import type { Issue, MeetingSummary, Proposal, ProposalDetail } from '../types';

const PAGE_SIZE = 10;

export function ProposalsPage() {
  const { user } = useAuth();
  const toast = useToast();
  const [searchParams, setSearchParams] = useSearchParams();

  const [proposals, setProposals] = useState<Proposal[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [searchInput, setSearchInput] = useState('');
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');

  // Detail drawer
  const [detail, setDetail] = useState<ProposalDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  // Lazy lookup lists for create/revise modal
  const [issues, setIssues] = useState<Issue[] | null>(null);
  const [meetings, setMeetings] = useState<MeetingSummary[] | null>(null);
  const [modalOpen, setModalOpen] = useState(searchParams.get('new') === '1');
  const [editing, setEditing] = useState<Proposal | null>(null);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState({
    issue_id: searchParams.get('issue') || '',
    supporting_meeting_id: '',
    title: '',
    description: '',
    proposed_solution: '',
    expected_impact: '',
  });

  const ensureLookups = async () => {
    if (issues !== null && meetings !== null) return;
    try {
      const [is, ms] = await Promise.all([api.listIssues(), api.listMeetings()]);
      setIssues(is);
      setMeetings(ms);
    } catch (err: any) {
      toast.push(err.message, 'error');
    }
  };

  useEffect(() => {
    if (modalOpen) ensureLookups();
  }, [modalOpen]);

  const didMount = useRef(false);
  useEffect(() => {
    if (!didMount.current) {
      didMount.current = true;
      return;
    }
    const t = setTimeout(() => {
      setPage(1);
      setSearch(searchInput.trim());
    }, 250);
    return () => clearTimeout(t);
  }, [searchInput]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.listProposalsPaged({
        search: search || undefined,
        status: statusFilter || undefined,
        limit: PAGE_SIZE,
        offset: (page - 1) * PAGE_SIZE,
      });
      setProposals(res.items);
      setTotal(res.total);
    } catch (err: any) {
      toast.push(err.message, 'error');
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter, page, toast]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    const openId = Number(searchParams.get('open'));
    if (openId) openDetail(openId);
  }, []);

  const openDetail = async (id: number) => {
    setDetailLoading(true);
    setDetail(null);
    try {
      setDetail(await api.getProposal(id));
    } catch (err: any) {
      toast.push(err.message, 'error');
    } finally {
      setDetailLoading(false);
    }
  };

  const closeDetail = () => {
    setDetail(null);
    setDetailLoading(false);
    if (searchParams.get('open')) {
      searchParams.delete('open');
      setSearchParams(searchParams, { replace: true });
    }
  };

  const openCreate = () => {
    setEditing(null);
    setForm({
      issue_id: issues?.[0]?.id ? String(issues[0].id) : '',
      supporting_meeting_id: '',
      title: '',
      description: '',
      proposed_solution: '',
      expected_impact: '',
    });
    setModalOpen(true);
  };

  const openRevise = (p: Proposal) => {
    setEditing(p);
    setForm({
      issue_id: String(p.issue_id),
      supporting_meeting_id: p.supporting_meeting_id ? String(p.supporting_meeting_id) : '',
      title: p.title,
      description: p.description,
      proposed_solution: p.proposed_solution,
      expected_impact: p.expected_impact || '',
    });
    setModalOpen(true);
  };

  const closeModal = () => {
    setModalOpen(false);
    setEditing(null);
    if (searchParams.get('new') || searchParams.get('issue')) {
      searchParams.delete('new');
      searchParams.delete('issue');
      setSearchParams(searchParams, { replace: true });
    }
  };

  const handleSave = async (submitNow: boolean) => {
    if (!form.title || !form.description || !form.proposed_solution || (!editing && !form.issue_id)) {
      toast.push('Please fill in all required fields.', 'error');
      return;
    }
    setSaving(true);
    try {
      if (editing) {
        await api.updateProposal(editing.id, {
          title: form.title,
          description: form.description,
          proposed_solution: form.proposed_solution,
          expected_impact: form.expected_impact || null,
          supporting_meeting_id: form.supporting_meeting_id ? Number(form.supporting_meeting_id) : null,
        });
        if (submitNow) {
          await api.submitProposal(editing.id);
          toast.push('Revised proposal resubmitted for HOD review.', 'success');
        } else {
          toast.push('Proposal draft updated.', 'success');
        }
      } else {
        await api.createProposal({
          issue_id: Number(form.issue_id),
          supporting_meeting_id: form.supporting_meeting_id ? Number(form.supporting_meeting_id) : null,
          title: form.title,
          description: form.description,
          proposed_solution: form.proposed_solution,
          expected_impact: form.expected_impact || null,
          submit_now: submitNow,
        });
        toast.push(submitNow ? 'Proposal submitted to HOD.' : 'Proposal saved as draft.', 'success');
      }
      closeModal();
      load();
      if (detail && editing && detail.id === editing.id) openDetail(editing.id);
    } catch (err: any) {
      toast.push(err.message, 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleSubmit = async (p: Proposal) => {
    try {
      await api.submitProposal(p.id);
      toast.push(`${p.proposal_code} submitted for HOD review.`, 'success');
      load();
      if (detail && detail.id === p.id) openDetail(p.id);
    } catch (err: any) {
      toast.push(err.message, 'error');
    }
  };

  return (
    <div>
      <PageHeader
        title="Proposals"
        subtitle="Select any proposal to view its full solution, linked issue, HOD remarks, and review history."
        actions={
          user?.role === 'faculty' ? (
            <button onClick={openCreate} className="btn-primary">
              <Plus className="h-4 w-4" /> New Proposal
            </button>
          ) : (
            <Link to="/hod-review" className="btn-primary">
              Open Review Queue
            </Link>
          )
        }
      />

      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1 max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            className="input-field pl-9"
            placeholder="Search proposals..."
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
          />
        </div>
        <select
          className="input-field w-full sm:w-48"
          value={statusFilter}
          onChange={(e) => {
            setPage(1);
            setStatusFilter(e.target.value);
          }}
        >
          <option value="">All statuses</option>
          <option value="draft">Draft</option>
          <option value="submitted">Submitted</option>
          <option value="changes_requested">Changes Requested</option>
          <option value="approved">Approved</option>
          <option value="rejected">Rejected</option>
        </select>
      </div>

      <div className="panel overflow-hidden">
        {loading ? (
          <SkeletonRows rows={5} />
        ) : proposals.length === 0 ? (
          <EmptyState icon={<ScrollText className="h-8 w-8" />} title="No proposals found" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead>
                <tr>
                  <th className="th-cell">Proposal Title</th>
                  <th className="th-cell">Submitted By</th>
                  <th className="th-cell">Submission Date</th>
                  <th className="th-cell">Approval Status</th>
                  <th className="th-cell text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {proposals.map((p) => (
                  <tr
                    key={p.id}
                    onClick={() => openDetail(p.id)}
                    className="cursor-pointer transition hover:bg-slate-50/80"
                  >
                    <td className="td-cell max-w-md">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="shrink-0 font-mono text-[11px] text-slate-400">{p.proposal_code}</span>
                        <span className="truncate font-medium text-slate-900">{p.title}</span>
                      </div>
                    </td>
                    <td className="td-cell text-xs text-slate-600 whitespace-nowrap">
                      {p.submitted_by_name || '—'}
                    </td>
                    <td className="td-cell text-xs text-slate-600 tabular-nums whitespace-nowrap">
                      {formatDate(p.submitted_at || p.created_at)}
                    </td>
                    <td className="td-cell">
                      <StatusBadge status={p.status} />
                    </td>
                    <td className="td-cell text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                      <div className="inline-flex items-center gap-1.5">
                        <button onClick={() => openDetail(p.id)} className="btn-secondary px-2.5 py-1 text-xs">
                          <Eye className="h-3.5 w-3.5" /> View
                        </button>
                        {user?.role === 'hod' && p.status === 'submitted' && (
                          <Link to={`/hod-review?proposal=${p.id}`} className="btn-primary px-2.5 py-1 text-xs">
                            Review
                          </Link>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Pagination page={page} pageSize={PAGE_SIZE} total={total} onPageChange={setPage} />
      </div>

      {/* Proposal Detail Slide-over Drawer */}
      <Drawer
        open={detailLoading || !!detail}
        onClose={closeDetail}
        title={detail ? `${detail.proposal_code} · ${detail.title}` : 'Loading proposal...'}
        subtitle={
          detail
            ? `Submitted by ${detail.submitted_by_name} · Rev ${detail.revision_number} · ${formatDate(detail.submitted_at || detail.created_at)}`
            : undefined
        }
      >
        {detailLoading || !detail ? (
          <LoadingState label="Loading proposal details..." />
        ) : (
          <div className="space-y-5 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <StatusBadge status={detail.status} />
                {detail.policy_code && (
                  <span className="rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 font-mono text-[11px] font-medium text-emerald-800">
                    Policy: {detail.policy_code}
                  </span>
                )}
              </div>
              <div className="flex items-center gap-2">
                {(detail.status === 'draft' || detail.status === 'changes_requested') && (
                  <>
                    <button onClick={() => openRevise(detail)} className="btn-secondary px-2.5 py-1 text-xs">
                      <Edit3 className="h-3.5 w-3.5" /> {detail.status === 'changes_requested' ? 'Revise' : 'Edit'}
                    </button>
                    <button onClick={() => handleSubmit(detail)} className="btn-primary px-2.5 py-1 text-xs">
                      <Send className="h-3.5 w-3.5" /> Submit
                    </button>
                  </>
                )}
                {user?.role === 'hod' && detail.status === 'submitted' && (
                  <Link to={`/hod-review?proposal=${detail.id}`} className="btn-primary px-3 py-1.5 text-xs">
                    Open HOD Review
                  </Link>
                )}
              </div>
            </div>

            {detail.latest_remarks && (
              <div className="rounded-md border border-amber-200 bg-amber-50/70 p-3 text-xs text-amber-900">
                <div className="font-semibold">Latest HOD Remarks</div>
                <p className="mt-1">{detail.latest_remarks}</p>
              </div>
            )}

            <div>
              <h3 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Description</h3>
              <p className="mt-1 text-sm leading-relaxed text-slate-700">{detail.description}</p>
            </div>

            <div>
              <h3 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Proposed Solution</h3>
              <p className="mt-1 rounded-md border border-borderline bg-slate-50 p-3 text-sm leading-relaxed text-slate-800">
                {detail.proposed_solution}
              </p>
            </div>

            {detail.expected_impact && (
              <div>
                <h3 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Expected Impact</h3>
                <p className="mt-1 text-sm text-slate-700">{detail.expected_impact}</p>
              </div>
            )}

            <div className="grid grid-cols-2 gap-3 rounded-md border border-borderline bg-slate-50/70 p-3 text-xs">
              <div>
                <div className="text-slate-400">Linked Issue</div>
                <Link to={`/issues?open=${detail.issue_id}`} className="mt-0.5 block font-medium text-navy-800 hover:underline">
                  {detail.issue_code} — {detail.issue_title}
                </Link>
              </div>
              <div>
                <div className="text-slate-400">Supporting MOM</div>
                <div className="mt-0.5 font-medium text-slate-700">
                  {detail.meeting_details ? (
                    <Link to={`/moms/${detail.meeting_details.mom_document_id}`} className="text-navy-800 hover:underline">
                      {detail.meeting_details.title}
                    </Link>
                  ) : (
                    '—'
                  )}
                </div>
              </div>
            </div>

            <div>
              <h3 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                Approval & Review History ({detail.reviews.length})
              </h3>
              {detail.reviews.length === 0 ? (
                <p className="mt-1.5 text-xs text-slate-400">No review actions recorded yet.</p>
              ) : (
                <div className="mt-2 space-y-2.5 border-l border-borderline pl-3">
                  {detail.reviews.map((r) => (
                    <div key={r.id} className="text-xs">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-medium text-slate-900">{r.reviewer_name}</span>
                        <StatusBadge status={r.new_status} />
                        <span className="text-[11px] text-slate-400">Rev {r.revision_number}</span>
                      </div>
                      {r.remarks && <p className="mt-0.5 text-slate-600">{r.remarks}</p>}
                      <div className="text-[11px] text-slate-400 tabular-nums">{formatDate(r.created_at)}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </Drawer>

      {/* Create / Revise Modal */}
      <Modal
        open={modalOpen}
        onClose={closeModal}
        title={editing ? `Revise ${editing.proposal_code}` : 'Create Proposal'}
        subtitle={editing?.latest_remarks ? `HOD Remarks: ${editing.latest_remarks}` : 'Only the HOD can approve submitted proposals.'}
        maxWidth="max-w-2xl"
      >
        <div className="space-y-4">
          {!editing && (
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="label-text">Linked Issue *</label>
                <select className="input-field" value={form.issue_id} onChange={(e) => setForm({ ...form, issue_id: e.target.value })}>
                  <option value="">Select an issue</option>
                  {(issues || []).map((i) => <option key={i.id} value={i.id}>{i.issue_code} — {i.title}</option>)}
                </select>
              </div>
              <div>
                <label className="label-text">Supporting MOM Meeting</label>
                <select className="input-field" value={form.supporting_meeting_id} onChange={(e) => setForm({ ...form, supporting_meeting_id: e.target.value })}>
                  <option value="">Auto from issue (if linked)</option>
                  {(meetings || []).map((m) => <option key={m.id} value={m.id}>{m.title}</option>)}
                </select>
              </div>
            </div>
          )}
          <div>
            <label className="label-text">Proposal Title *</label>
            <input className="input-field" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
          </div>
          <div>
            <label className="label-text">Description *</label>
            <textarea rows={3} className="input-field" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
          </div>
          <div>
            <label className="label-text">Proposed Solution *</label>
            <textarea rows={3} className="input-field" value={form.proposed_solution} onChange={(e) => setForm({ ...form, proposed_solution: e.target.value })} />
          </div>
          <div>
            <label className="label-text">Expected Impact (optional)</label>
            <input className="input-field" value={form.expected_impact} onChange={(e) => setForm({ ...form, expected_impact: e.target.value })} />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={closeModal} className="btn-secondary" disabled={saving}>Cancel</button>
            <button type="button" onClick={() => handleSave(false)} className="btn-secondary" disabled={saving}>Save Draft</button>
            <button type="button" onClick={() => handleSave(true)} className="btn-primary" disabled={saving}>
              <Send className="h-3.5 w-3.5" /> {editing ? 'Save & Resubmit' : 'Submit to HOD'}
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
