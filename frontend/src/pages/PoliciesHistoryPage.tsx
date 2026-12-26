import React, { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { BookOpenCheck, History, Search } from 'lucide-react';
import { api } from '../api/client';
import { EmptyState, LoadingState, PageHeader, formatDate } from '../components/ui/Primitives';
import { useToast } from '../context/ToastContext';
import type { DecisionHistoryItem, Policy } from '../types';

export function PoliciesHistoryPage() {
  const toast = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const [tab, setTab] = useState<'policies' | 'history'>(
    searchParams.get('tab') === 'history' ? 'history' : 'policies'
  );
  const [search, setSearch] = useState('');
  const [eventFilter, setEventFilter] = useState('');
  const [policies, setPolicies] = useState<Policy[]>([]);
  const [history, setHistory] = useState<DecisionHistoryItem[]>([]);
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      const [pols, hist] = await Promise.all([
        api.listPolicies({ search: search || undefined }),
        api.listHistory({ search: search || undefined, event_type: eventFilter || undefined }),
      ]);
      setPolicies(pols);
      setHistory(hist);
    } catch (err: any) {
      toast.push(err.message, 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const t = setTimeout(load, search ? 250 : 0);
    return () => clearTimeout(t);
  }, [eventFilter, search]);

  const switchTab = (next: 'policies' | 'history') => {
    setTab(next);
    searchParams.set('tab', next);
    setSearchParams(searchParams, { replace: true });
  };

  return (
    <div>
      <PageHeader
        title="Policies & Decision History"
        subtitle="Audit-ready record of HOD-approved policies and the chronological departmental decision log."
      />

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3 border-b border-borderline">
        <div className="flex gap-5">
          <button
            onClick={() => switchTab('policies')}
            className={`inline-flex items-center gap-1.5 border-b-2 pb-2.5 text-sm font-medium transition ${
              tab === 'policies' ? 'border-navy-800 text-navy-900' : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            <BookOpenCheck className="h-4 w-4" /> Approved Policies ({policies.length})
          </button>
          <button
            onClick={() => switchTab('history')}
            className={`inline-flex items-center gap-1.5 border-b-2 pb-2.5 text-sm font-medium transition ${
              tab === 'history' ? 'border-navy-800 text-navy-900' : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            <History className="h-4 w-4" /> Decision History ({history.length})
          </button>
        </div>

        <div className="flex items-center gap-2 pb-2">
          <div className="relative w-64">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
            <input
              className="input-field py-1.5 pl-8 text-xs"
              placeholder="Search records..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          {tab === 'history' && (
            <select
              className="input-field w-44 py-1.5 text-xs"
              value={eventFilter}
              onChange={(e) => setEventFilter(e.target.value)}
            >
              <option value="">All event types</option>
              <option value="policy_approved">Policy Approved</option>
              <option value="proposal_submitted">Proposal Submitted</option>
              <option value="proposal_resubmitted">Proposal Resubmitted</option>
              <option value="proposal_changes_requested">Changes Requested</option>
              <option value="proposal_rejected">Proposal Rejected</option>
              <option value="mom_verified">MOM Verified</option>
            </select>
          )}
        </div>
      </div>

      {loading ? (
        <LoadingState />
      ) : tab === 'policies' ? (
        <div className="panel overflow-hidden">
          {policies.length === 0 ? (
            <EmptyState
              icon={<BookOpenCheck className="h-8 w-8" />}
              title="No approved policies yet"
              description="Policies are recorded exclusively when the Head of Department approves a submitted proposal."
            />
          ) : (
            <div className="divide-y divide-slate-100">
              {policies.map((p) => (
                <article key={p.id} className="p-5 hover:bg-slate-50/60">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="rounded bg-emerald-50 border border-emerald-200 px-2 py-0.5 font-mono text-[11px] font-semibold text-emerald-800">
                          {p.policy_code}
                        </span>
                        <h3 className="text-sm font-semibold text-slate-900">{p.title}</h3>
                      </div>
                      <p className="mt-1.5 text-xs text-slate-600 max-w-3xl">{p.summary}</p>
                    </div>
                    <div className="text-right text-xs text-slate-500 tabular-nums shrink-0">
                      <div>Approved {formatDate(p.approved_at)}</div>
                      <div className="text-slate-700 font-medium">{p.approved_by_name}</div>
                      {p.effective_date && <div className="text-[11px] text-emerald-700">Effective {formatDate(p.effective_date)}</div>}
                    </div>
                  </div>
                  <div className="mt-3 rounded border border-borderline bg-slate-50 px-3 py-2 text-xs text-slate-800">
                    <span className="font-semibold text-slate-600">Approved Decision: </span>
                    {p.approved_solution}
                  </div>
                  <div className="mt-2.5 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-500">
                    <span>Proposal: <strong className="text-slate-700">{p.proposal_code}</strong></span>
                    <span>Issue: <strong className="text-slate-700">{p.issue_code}</strong></span>
                    {p.source_meeting_title && <span>Source MOM: <strong className="text-slate-700">{p.source_meeting_title}</strong></span>}
                    {p.approval_remarks && <span>Remarks: {p.approval_remarks}</span>}
                  </div>
                </article>
              ))}
            </div>
          )}
        </div>
      ) : (
        <div className="panel overflow-hidden">
          {history.length === 0 ? (
            <EmptyState icon={<History className="h-8 w-8" />} title="No decision history events found" />
          ) : (
            <div className="divide-y divide-slate-100">
              {history.map((h) => (
                <div key={h.id} className="flex flex-col gap-1 px-5 py-3.5 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-slate-600">
                        {h.event_type.replace(/_/g, ' ')}
                      </span>
                      <span className="text-sm font-medium text-slate-900">{h.title}</span>
                    </div>
                    <p className="mt-1 text-xs text-slate-600">{h.description}</p>
                  </div>
                  <div className="shrink-0 text-xs text-slate-500 sm:text-right tabular-nums">
                    <div>{formatDate(h.event_date)}</div>
                    <div className="text-[11px] text-slate-400">{h.actor_name || 'System'}</div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
