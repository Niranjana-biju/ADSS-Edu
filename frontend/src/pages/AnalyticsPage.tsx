import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import { LoadingState, PageHeader, StatStrip } from '../components/ui/Primitives';

function BarRow({ label, count, max, color }: { label: string; count: number; max: number; color: string }) {
  const pct = max > 0 ? Math.round((count / max) * 100) : 0;
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-xs">
        <span className="font-medium text-slate-700">{label}</span>
        <span className="tabular-nums text-slate-500">{count}</span>
      </div>
      <div className="h-2 w-full overflow-hidden rounded bg-slate-100">
        <div className={`h-full rounded transition-all ${color}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

export function AnalyticsPage() {
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.analytics().then(setData).catch((err) => setError(err.message));
  }, []);

  if (error) return <div className="rounded border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>;
  if (!data) return <LoadingState label="Computing live analytics from database..." />;

  const maxIssue = Math.max(1, ...data.issues_by_status.map((x: any) => x.count));
  const maxProp = Math.max(1, ...data.proposals_by_status.map((x: any) => x.count));
  const actionSummary = data.action_items_summary;
  const maxAction = Math.max(1, actionSummary.completed, actionSummary.in_progress, actionSummary.pending, actionSummary.overdue);
  const maxTrend = Math.max(1, ...data.decision_trends.map((x: any) => x.events));

  return (
    <div>
      <PageHeader
        title="Departmental Analytics"
        subtitle="Live operational summaries computed directly from verified PostgreSQL records."
      />

      <StatStrip
        items={[
          { label: 'Total Issues', value: data.totals.issues, tone: 'navy' },
          { label: 'Total Proposals', value: data.totals.proposals, tone: 'default' },
          { label: 'Action Items', value: data.totals.action_items, tone: 'amber' },
          { label: 'Approved Policies', value: data.totals.approved_policies, tone: 'emerald' },
        ]}
      />

      <div className="grid gap-5 md:grid-cols-2">
        <section className="panel p-5">
          <h2 className="mb-4 text-sm font-semibold text-slate-900">Issues by Status</h2>
          <div className="space-y-3">
            {data.issues_by_status.map((row: any) => (
              <BarRow key={row.status} label={row.label} count={row.count} max={maxIssue} color={row.status === 'resolved' ? 'bg-[#1F4959]' : 'bg-[#001625]'} />
            ))}
          </div>
        </section>

        <section className="panel p-5">
          <h2 className="mb-4 text-sm font-semibold text-[#242424]">Proposals by Status</h2>
          <div className="space-y-3">
            {data.proposals_by_status.map((row: any) => (
              <BarRow
                key={row.status}
                label={row.label}
                count={row.count}
                max={maxProp}
                color={
                  row.status === 'approved'
                    ? 'bg-[#1F4959]'
                    : row.status === 'rejected'
                    ? 'bg-red-600'
                    : row.status === 'changes_requested'
                    ? 'bg-amber-500'
                    : 'bg-[#001625]'
                }
              />
            ))}
          </div>
        </section>

        <section className="panel p-5">
          <h2 className="mb-4 text-sm font-semibold text-[#242424]">Action Item Completion</h2>
          <div className="space-y-3">
            <BarRow label="Completed" count={actionSummary.completed} max={maxAction} color="bg-[#1F4959]" />
            <BarRow label="In Progress" count={actionSummary.in_progress} max={maxAction} color="bg-[#001625]" />
            <BarRow label="Not Started" count={actionSummary.pending} max={maxAction} color="bg-[#5C7C89]" />
            <BarRow label="Blocked" count={actionSummary.blocked || 0} max={maxAction} color="bg-amber-500" />
            <BarRow label="Overdue" count={actionSummary.overdue} max={maxAction} color="bg-red-600" />
          </div>
        </section>

        <section className="panel p-5">
          <h2 className="mb-4 text-sm font-semibold text-[#242424]">Departmental Decision Trends</h2>
          {data.decision_trends.length === 0 ? (
            <p className="text-xs text-[#5C7C89]">No decision events recorded yet.</p>
          ) : (
            <div className="space-y-3">
              {data.decision_trends.map((t: any) => (
                <BarRow key={t.month} label={t.month} count={t.events} max={maxTrend} color="bg-[#1F4959]" />
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
