import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { AlertTriangle, Eye, Plus, Search, FileText } from 'lucide-react';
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
import { useToast } from '../context/ToastContext';
import type { Issue, IssueDetail, IssuePriority, IssueStatus, MeetingSummary, Thread } from '../types';

const PAGE_SIZE = 10;

export function IssuesPage() {
  const toast = useToast();
  const [searchParams, setSearchParams] = useSearchParams();

  const [issues, setIssues] = useState<Issue[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [searchInput, setSearchInput] = useState('');
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [priorityFilter, setPriorityFilter] = useState('');

  // Detail drawer state
  const [detail, setDetail] = useState<IssueDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  // Create modal state (threads/meetings loaded lazily only when modal opens)
  const [openModal, setOpenModal] = useState(false);
  const [threads, setThreads] = useState<Thread[] | null>(null);
  const [meetings, setMeetings] = useState<MeetingSummary[] | null>(null);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState({
    title: '',
    description: '',
    thread_id: '',
    meeting_id: '',
    responsible_person: '',
    priority: 'medium' as IssuePriority,
  });

  // Debounce search cleanly without double-fetching on mount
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

  const loadIssues = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.listIssuesPaged({
        search: search || undefined,
        status: statusFilter || undefined,
        priority: priorityFilter || undefined,
        limit: PAGE_SIZE,
        offset: (page - 1) * PAGE_SIZE,
      });
      setIssues(res.items);
      setTotal(res.total);
    } catch (err: any) {
      toast.push(err.message, 'error');
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter, priorityFilter, page, toast]);

  useEffect(() => {
    loadIssues();
  }, [loadIssues]);

  // Open detail drawer from ?open=ID
  useEffect(() => {
    const openId = Number(searchParams.get('open'));
    if (openId) openDetail(openId);
  }, []);

  const openDetail = async (issueId: number) => {
    setDetailLoading(true);
    setDetail(null);
    try {
      const d = await api.getIssue(issueId);
      setDetail(d);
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

  const handleOpenCreate = async () => {
    setOpenModal(true);
    if (threads === null || meetings === null) {
      try {
        const [th, mt] = await Promise.all([api.listThreads(), api.listMeetings()]);
        setThreads(th);
        setMeetings(mt);
      } catch (err: any) {
        toast.push(err.message, 'error');
      }
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await api.createIssue({
        title: form.title,
        description: form.description,
        thread_id: form.thread_id ? Number(form.thread_id) : null,
        meeting_id: form.meeting_id ? Number(form.meeting_id) : null,
        responsible_person: form.responsible_person || null,
        priority: form.priority,
      });
      toast.push('Issue created.', 'success');
      setOpenModal(false);
      setForm({ title: '', description: '', thread_id: '', meeting_id: '', responsible_person: '', priority: 'medium' });
      loadIssues();
    } catch (err: any) {
      toast.push(err.message, 'error');
    } finally {
      setSaving(false);
    }
  };

  const changeStatus = async (issueId: number, status: IssueStatus) => {
    try {
      const updated = await api.updateIssue(issueId, { status });
      setIssues((prev) => prev.map((i) => (i.id === issueId ? updated : i)));
      if (detail && detail.id === issueId) {
        setDetail(await api.getIssue(issueId));
      }
      toast.push('Issue status updated.', 'success');
    } catch (err: any) {
      toast.push(err.message, 'error');
    }
  };

  return (
    <div>
      <PageHeader
        title="Issues"
        subtitle="Track departmental issues. Select any row to view its full description, source meeting, and linked proposals."
        actions={
          <button onClick={handleOpenCreate} className="btn-primary">
            <Plus className="h-4 w-4" /> New Issue
          </button>
        }
      />

      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center">
        <div className="relative flex-1 max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            className="input-field pl-9"
            placeholder="Search by ID, title, or faculty..."
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
          />
        </div>
        <select
          className="input-field w-full sm:w-40"
          value={statusFilter}
          onChange={(e) => {
            setPage(1);
            setStatusFilter(e.target.value);
          }}
        >
          <option value="">All statuses</option>
          <option value="open">Open</option>
          <option value="in_review">In Review</option>
          <option value="in_progress">In Progress</option>
          <option value="resolved">Resolved</option>
          <option value="closed">Closed</option>
        </select>
        <select
          className="input-field w-full sm:w-36"
          value={priorityFilter}
          onChange={(e) => {
            setPage(1);
            setPriorityFilter(e.target.value);
          }}
        >
          <option value="">All priorities</option>
          <option value="low">Low</option>
          <option value="medium">Medium</option>
          <option value="high">High</option>
          <option value="critical">Critical</option>
        </select>
      </div>

      <div className="panel overflow-hidden">
        {loading ? (
          <SkeletonRows rows={6} />
        ) : issues.length === 0 ? (
          <EmptyState
            icon={<AlertTriangle className="h-8 w-8" />}
            title="No issues found"
            description="Adjust your filters or create a new departmental issue."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead>
                <tr>
                  <th className="th-cell">Issue</th>
                  <th className="th-cell">Assigned Faculty</th>
                  <th className="th-cell">Priority</th>
                  <th className="th-cell">Status</th>
                  <th className="th-cell text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {issues.map((i) => (
                  <tr
                    key={i.id}
                    onClick={() => openDetail(i.id)}
                    className="cursor-pointer transition hover:bg-slate-50/80"
                  >
                    <td className="td-cell max-w-md">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="shrink-0 font-mono text-[11px] font-medium text-slate-400">
                          {i.issue_code}
                        </span>
                        <span className="truncate font-medium text-slate-900">{i.title}</span>
                      </div>
                    </td>
                    <td className="td-cell text-xs text-slate-600 whitespace-nowrap">
                      {i.responsible_person || '—'}
                    </td>
                    <td className="td-cell">
                      <StatusBadge status={i.priority} />
                    </td>
                    <td className="td-cell" onClick={(e) => e.stopPropagation()}>
                      {i.can_edit ? (
                        <select
                          value={i.status}
                          onChange={(e) => changeStatus(i.id, e.target.value as IssueStatus)}
                          className="rounded-xl border border-[#DCE5E9] bg-white px-2.5 py-1 text-xs font-medium text-[#242424] focus:border-[#1F4959] focus:outline-none"
                        >
                          <option value="open">Open</option>
                          <option value="in_review">In Review</option>
                          <option value="in_progress">In Progress</option>
                          <option value="resolved">Resolved</option>
                          <option value="closed">Closed</option>
                        </select>
                      ) : (
                        <StatusBadge status={i.status} />
                      )}
                    </td>
                    <td className="td-cell text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                      <button
                        onClick={() => openDetail(i.id)}
                        className="btn-secondary px-2.5 py-1 text-xs"
                      >
                        <Eye className="h-3.5 w-3.5" /> View
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Pagination page={page} pageSize={PAGE_SIZE} total={total} onPageChange={setPage} />
      </div>

      {/* Issue Detail Slide-over Drawer */}
      <Drawer
        open={detailLoading || !!detail}
        onClose={closeDetail}
        title={detail ? `${detail.issue_code} · ${detail.title}` : 'Loading issue...'}
        subtitle={detail ? `Assigned to ${detail.responsible_person || 'Unassigned'} · Updated ${formatDate(detail.updated_at)}` : undefined}
      >
        {detailLoading || !detail ? (
          <LoadingState label="Loading issue details..." />
        ) : (
          <div className="space-y-5 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge status={detail.priority} />
              {detail.can_edit ? (
                <select
                  value={detail.status}
                  onChange={(e) => changeStatus(detail.id, e.target.value as IssueStatus)}
                  className="rounded-xl border border-[#DCE5E9] bg-white px-2.5 py-1 text-xs font-medium text-[#242424] focus:border-[#1F4959] focus:outline-none"
                >
                  <option value="open">Open</option>
                  <option value="in_review">In Review</option>
                  <option value="in_progress">In Progress</option>
                  <option value="resolved">Resolved</option>
                  <option value="closed">Closed</option>
                </select>
              ) : (
                <StatusBadge status={detail.status} />
              )}
              <Link to={`/proposals?new=1&issue=${detail.id}`} className="btn-primary ml-auto px-3 py-1.5 text-xs">
                Create Proposal
              </Link>
            </div>

            <div>
              <h3 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Description</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-slate-700">{detail.description}</p>
            </div>

            <div className="grid grid-cols-2 gap-3 rounded-md border border-borderline bg-slate-50/70 p-3 text-xs">
              <div>
                <div className="text-slate-400">Source Meeting</div>
                {detail.meeting_title && detail.mom_document_id ? (
                  <Link
                    to={`/moms/${detail.mom_document_id}`}
                    className="mt-0.5 inline-flex items-center gap-1 font-medium text-navy-800 hover:underline"
                  >
                    <FileText className="h-3 w-3" /> {detail.meeting_title}
                  </Link>
                ) : (
                  <div className="mt-0.5 font-medium text-slate-700">{detail.meeting_title || 'Manual Entry'}</div>
                )}
              </div>
              <div>
                <div className="text-slate-400">Thread</div>
                {detail.thread_id && detail.thread_title ? (
                  <Link to={`/threads/${detail.thread_id}`} className="mt-0.5 block font-medium text-navy-800 hover:underline">
                    {detail.thread_title}
                  </Link>
                ) : (
                  <div className="mt-0.5 text-slate-600">—</div>
                )}
              </div>
            </div>

            <div>
              <h3 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                Linked Proposals ({detail.linked_proposals.length})
              </h3>
              {detail.linked_proposals.length === 0 ? (
                <p className="mt-1.5 text-xs text-slate-400">No proposals linked yet.</p>
              ) : (
                <div className="mt-2 divide-y divide-slate-100 rounded border border-borderline">
                  {detail.linked_proposals.map((p) => (
                    <Link
                      key={p.id}
                      to={`/proposals?open=${p.id}`}
                      className="flex items-center justify-between gap-2 px-3 py-2 text-xs hover:bg-slate-50"
                    >
                      <span className="truncate font-medium text-navy-800">
                        <span className="mr-1.5 font-mono text-slate-400">{p.proposal_code}</span>
                        {p.title}
                      </span>
                      <StatusBadge status={p.status} />
                    </Link>
                  ))}
                </div>
              )}
            </div>

            <div>
              <h3 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                Linked Action Items ({detail.linked_action_items.length})
              </h3>
              {detail.linked_action_items.length === 0 ? (
                <p className="mt-1.5 text-xs text-slate-400">No action items linked.</p>
              ) : (
                <div className="mt-2 divide-y divide-slate-100 rounded border border-borderline">
                  {detail.linked_action_items.map((a) => (
                    <Link
                      key={a.id}
                      to={`/action-items?open=${a.id}`}
                      className="flex items-center justify-between gap-2 px-3 py-2 text-xs hover:bg-slate-50"
                    >
                      <span className="truncate text-slate-800">{a.task_description}</span>
                      <StatusBadge status={a.status} />
                    </Link>
                  ))}
                </div>
              )}
            </div>

            <div>
              <h3 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">History</h3>
              {detail.history.length === 0 ? (
                <p className="mt-1.5 text-xs text-slate-400">No recorded history events yet.</p>
              ) : (
                <div className="mt-2 space-y-2 border-l border-borderline pl-3">
                  {detail.history.map((h) => (
                    <div key={h.id} className="text-xs">
                      <div className="font-medium text-slate-800">{h.title}</div>
                      <div className="text-[11px] text-slate-500">
                        {h.actor_name || 'System'} · {formatDate(h.event_date)}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </Drawer>

      {/* Create Issue Modal */}
      <Modal open={openModal} onClose={() => setOpenModal(false)} title="Create Issue">
        <form onSubmit={handleCreate} className="space-y-4">
          <div>
            <label className="label-text">Title *</label>
            <input required className="input-field" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
          </div>
          <div>
            <label className="label-text">Description *</label>
            <textarea required rows={3} className="input-field" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="label-text">Link to Thread</label>
              <select className="input-field" value={form.thread_id} onChange={(e) => setForm({ ...form, thread_id: e.target.value })}>
                <option value="">None</option>
                {(threads || []).map((t) => <option key={t.id} value={t.id}>{t.code} — {t.title}</option>)}
              </select>
            </div>
            <div>
              <label className="label-text">Source Meeting</label>
              <select className="input-field" value={form.meeting_id} onChange={(e) => setForm({ ...form, meeting_id: e.target.value })}>
                <option value="">Manual entry</option>
                {(meetings || []).map((m) => <option key={m.id} value={m.id}>{m.title}</option>)}
              </select>
            </div>
            <div>
              <label className="label-text">Assigned Faculty</label>
              <input className="input-field" value={form.responsible_person} onChange={(e) => setForm({ ...form, responsible_person: e.target.value })} />
            </div>
            <div>
              <label className="label-text">Priority</label>
              <select className="input-field" value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value as IssuePriority })}>
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
                <option value="critical">Critical</option>
              </select>
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setOpenModal(false)} className="btn-secondary">Cancel</button>
            <button type="submit" disabled={saving} className="btn-primary">{saving ? 'Saving...' : 'Create Issue'}</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
