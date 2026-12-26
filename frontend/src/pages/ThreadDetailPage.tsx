import React, { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, CheckCircle2, FileText, AlertTriangle, ScrollText, BookOpenCheck } from 'lucide-react';
import { api } from '../api/client';
import { LoadingState, PageHeader, StatusBadge, formatDate } from '../components/ui/Primitives';
import { useToast } from '../context/ToastContext';
import type { ThreadDetail } from '../types';

export function ThreadDetailPage() {
  const { id } = useParams();
  const toast = useToast();
  const [thread, setThread] = useState<ThreadDetail | null>(null);
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      setThread(await api.getThread(Number(id)));
    } catch (err: any) {
      toast.push(err.message, 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, [id]);

  const toggleStatus = async () => {
    if (!thread) return;
    const next = thread.status === 'open' ? 'closed' : 'open';
    try {
      await api.updateThread(thread.id, { status: next });
      toast.push(`Thread marked as ${next}.`, 'success');
      load();
    } catch (err: any) {
      toast.push(err.message, 'error');
    }
  };

  if (loading || !thread) return <LoadingState label="Loading thread timeline..." />;

  const iconFor = (type: string) => {
    if (type === 'meeting') return <FileText className="h-3.5 w-3.5 text-navy-700" />;
    if (type === 'issue') return <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />;
    if (type === 'proposal') return <ScrollText className="h-3.5 w-3.5 text-navy-600" />;
    if (type === 'policy') return <BookOpenCheck className="h-3.5 w-3.5 text-emerald-700" />;
    return <CheckCircle2 className="h-3.5 w-3.5 text-slate-500" />;
  };

  return (
    <div>
      <div className="mb-3">
        <Link to="/threads" className="inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-navy-800">
          <ArrowLeft className="h-3.5 w-3.5" /> Back to Threads
        </Link>
      </div>

      <PageHeader
        title={`${thread.code} · ${thread.title}`}
        subtitle={thread.description || thread.category || 'Ongoing administrative matter'}
        actions={
          <>
            <StatusBadge status={thread.status} />
            <button onClick={toggleStatus} className="btn-secondary text-xs py-1.5 px-3">
              {thread.status === 'open' ? 'Close Thread' : 'Reopen Thread'}
            </button>
          </>
        }
      />

      <div className="grid gap-5 lg:grid-cols-12">
        {/* Chronological Timeline */}
        <section className="panel overflow-hidden lg:col-span-8">
          <div className="border-b border-borderline px-4 py-3">
            <h2 className="text-sm font-semibold text-slate-900">Chronological History ({thread.timeline.length})</h2>
          </div>
          <div className="divide-y divide-slate-100">
            {thread.timeline.length === 0 ? (
              <div className="px-4 py-10 text-center text-xs text-slate-500">
                No linked meetings, issues, proposals, or policies yet.
              </div>
            ) : (
              thread.timeline.map((ev, idx) => (
                <div key={idx} className="flex items-start gap-3 px-4 py-3.5">
                  <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-borderline bg-slate-50">
                    {iconFor(ev.event_type)}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="text-sm font-medium text-slate-900">
                        <span className="mr-1.5 uppercase text-[10px] font-semibold tracking-wide text-slate-500">
                          {ev.event_type}
                        </span>
                        {ev.title}
                      </div>
                      {ev.status && <StatusBadge status={ev.status} />}
                    </div>
                    {ev.subtitle && <p className="mt-0.5 text-xs text-slate-600">{ev.subtitle}</p>}
                    <div className="mt-1 text-[11px] text-slate-400 tabular-nums">
                      {formatDate(ev.timestamp)}
                      {ev.reference_code ? ` · ${ev.reference_code}` : ''}
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </section>

        {/* Linked Records Summary */}
        <div className="space-y-4 lg:col-span-4">
          <section className="panel overflow-hidden">
            <div className="border-b border-borderline px-4 py-2.5 text-xs font-semibold uppercase tracking-wide text-slate-600">
              Linked Meetings ({thread.meetings.length})
            </div>
            <div className="divide-y divide-slate-100">
              {thread.meetings.length === 0 ? (
                <div className="px-4 py-4 text-xs text-slate-400">None linked.</div>
              ) : (
                thread.meetings.map((m) => (
                  <Link key={m.id} to={`/moms/${m.mom_document_id}`} className="block px-4 py-2.5 hover:bg-slate-50">
                    <div className="text-xs font-medium text-navy-800">{m.title}</div>
                    <div className="text-[11px] text-slate-500 tabular-nums">{m.meeting_date || 'Undated'}</div>
                  </Link>
                ))
              )}
            </div>
          </section>

          <section className="panel overflow-hidden">
            <div className="border-b border-borderline px-4 py-2.5 text-xs font-semibold uppercase tracking-wide text-slate-600">
              Approved Policies ({thread.policies.length})
            </div>
            <div className="divide-y divide-slate-100">
              {thread.policies.length === 0 ? (
                <div className="px-4 py-4 text-xs text-slate-400">No approved policies yet.</div>
              ) : (
                thread.policies.map((p) => (
                  <div key={p.id} className="px-4 py-2.5">
                    <div className="text-xs font-medium text-emerald-800">{p.policy_code} — {p.title}</div>
                    <div className="text-[11px] text-slate-500">{p.approved_by_name} · {formatDate(p.approved_at)}</div>
                  </div>
                ))
              )}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}
