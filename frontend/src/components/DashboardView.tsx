import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, AlertCircle, Clock, Upload, ClipboardCheck } from 'lucide-react';
import { api } from '../api/client';
import { PageHeader, SkeletonRows, StatStrip, StatusBadge, formatDate } from '../components/ui/Primitives';
import { useAuth } from '../context/AuthContext';

export function DashboardView({ mode }: { mode: 'faculty' | 'hod' }) {
  const { user } = useAuth();
  const [counts, setCounts] = useState<any>(null);
  const [issues, setIssues] = useState<any[] | null>(null);
  const [deadlines, setDeadlines] = useState<any[] | null>(null);
  const [proposals, setProposals] = useState<any[] | null>(null);
  const [activity, setActivity] = useState<any[] | null>(null);
  const [sectionErr, setSectionErr] = useState<Record<string, string>>({});

  useEffect(() => {
    let active = true;
    const setErr = (k: string, msg: string) => {
      if (active) setSectionErr((prev) => ({ ...prev, [k]: msg }));
    };

    // Load all 5 independent sections in parallel; one slow section never blocks the rest
    api.dashboardCounts()
      .then((d) => active && setCounts(d))
      .catch((e) => setErr('counts', e.message));

    api.dashboardTopIssues()
      .then((d) => active && setIssues(d))
      .catch((e) => setErr('issues', e.message));

    api.dashboardUpcomingDeadlines()
      .then((d) => active && setDeadlines(d))
      .catch((e) => setErr('deadlines', e.message));

    api.dashboardRecentProposals()
      .then((d) => active && setProposals(d))
      .catch((e) => setErr('proposals', e.message));

    api.dashboardRecentActivity()
      .then((d) => active && setActivity(d))
      .catch((e) => setErr('activity', e.message));

    return () => {
      active = false;
    };
  }, []);

  return (
    <div>
      <PageHeader
        title={mode === 'hod' ? 'HOD Dashboard' : 'Dashboard'}
        subtitle={
          mode === 'hod'
            ? `Departmental overview for ${user?.full_name}.`
            : `Welcome back, ${user?.full_name}.`
        }
        actions={
          mode === 'hod' ? (
            <Link to="/hod-review" className="btn-accent">
              <ClipboardCheck className="h-4 w-4" />
              Review Queue{counts ? ` (${counts.awaiting_review})` : ''}
            </Link>
          ) : (
            <Link to="/moms?upload=1" className="btn-accent">
              <Upload className="h-4 w-4" />
              Upload MOM
            </Link>
          )
        }
      />

      <StatStrip
        items={[
          { label: 'Open Issues', value: counts ? counts.open_issues : '—', tone: 'navy' },
          { label: 'Pending Proposals', value: counts ? counts.pending_proposals : '—', tone: 'amber' },
          { label: 'Upcoming Deadlines', value: counts ? counts.upcoming_deadlines : '—', tone: 'default' },
          {
            label: 'Overdue Actions',
            value: counts ? counts.overdue_actions : '—',
            tone: counts && counts.overdue_actions > 0 ? 'red' : 'emerald',
          },
        ]}
      />

      <div className="grid gap-5 lg:grid-cols-2">
        {/* 1. Top Priority Issues */}
        <section className="panel overflow-hidden">
          <div className="flex items-center justify-between border-b border-borderline px-4 py-3">
            <h2 className="text-sm font-semibold text-slate-900">Top Priority Issues</h2>
            <Link to="/issues" className="inline-flex items-center gap-1 text-xs font-medium text-navy-700 hover:underline">
              View all <ArrowRight className="h-3 w-3" />
            </Link>
          </div>
          {sectionErr.issues ? (
            <div className="p-4 text-xs text-red-700">{sectionErr.issues}</div>
          ) : issues === null ? (
            <SkeletonRows rows={4} />
          ) : issues.length === 0 ? (
            <div className="px-4 py-8 text-center text-xs text-slate-500">No open issues.</div>
          ) : (
            <div className="divide-y divide-slate-100">
              {issues.map((i) => (
                <Link
                  key={i.id}
                  to={`/issues?open=${i.id}`}
                  className="flex items-center justify-between gap-3 px-4 py-2.5 transition hover:bg-slate-50"
                >
                  <div className="min-w-0">
                    <div className="truncate text-sm font-medium text-slate-800">
                      <span className="mr-2 font-mono text-[11px] font-normal text-slate-400">{i.issue_code}</span>
                      {i.title}
                    </div>
                    <div className="text-[11px] text-slate-500">{i.responsible_person || 'Unassigned'}</div>
                  </div>
                  <StatusBadge status={i.priority} />
                </Link>
              ))}
            </div>
          )}
        </section>

        {/* 2. Next Five Upcoming Deadlines */}
        <section className="panel overflow-hidden">
          <div className="flex items-center justify-between border-b border-borderline px-4 py-3">
            <h2 className="text-sm font-semibold text-slate-900">Upcoming Deadlines</h2>
            <Link to="/action-items" className="inline-flex items-center gap-1 text-xs font-medium text-navy-700 hover:underline">
              Action items <ArrowRight className="h-3 w-3" />
            </Link>
          </div>
          {sectionErr.deadlines ? (
            <div className="p-4 text-xs text-red-700">{sectionErr.deadlines}</div>
          ) : deadlines === null ? (
            <SkeletonRows rows={4} />
          ) : deadlines.length === 0 ? (
            <div className="px-4 py-8 text-center text-xs text-slate-500">No upcoming deadlines.</div>
          ) : (
            <div className="divide-y divide-slate-100">
              {deadlines.map((a) => (
                <Link
                  key={a.id}
                  to={`/action-items?open=${a.id}`}
                  className="flex items-center justify-between gap-3 px-4 py-2.5 transition hover:bg-slate-50"
                >
                  <div className="min-w-0">
                    <div className="truncate text-sm font-medium text-slate-800">{a.task_description}</div>
                    <div className="text-[11px] text-slate-500">{a.owner_name || 'Unassigned'}</div>
                  </div>
                  <span
                    className={`inline-flex shrink-0 items-center gap-1 text-xs tabular-nums ${
                      a.is_overdue ? 'font-medium text-red-700' : 'text-slate-500'
                    }`}
                  >
                    {a.is_overdue ? <AlertCircle className="h-3 w-3" /> : <Clock className="h-3 w-3" />}
                    {formatDate(a.due_date)}
                  </span>
                </Link>
              ))}
            </div>
          )}
        </section>

        {/* 3. Recently Updated Proposals */}
        <section className="panel overflow-hidden">
          <div className="flex items-center justify-between border-b border-borderline px-4 py-3">
            <h2 className="text-sm font-semibold text-slate-900">Recently Updated Proposals</h2>
            <Link
              to={mode === 'hod' ? '/hod-review' : '/proposals'}
              className="inline-flex items-center gap-1 text-xs font-medium text-navy-700 hover:underline"
            >
              {mode === 'hod' ? 'Review queue' : 'Proposals'} <ArrowRight className="h-3 w-3" />
            </Link>
          </div>
          {sectionErr.proposals ? (
            <div className="p-4 text-xs text-red-700">{sectionErr.proposals}</div>
          ) : proposals === null ? (
            <SkeletonRows rows={3} />
          ) : proposals.length === 0 ? (
            <div className="px-4 py-8 text-center text-xs text-slate-500">No proposals yet.</div>
          ) : (
            <div className="divide-y divide-slate-100">
              {proposals.map((p) => (
                <Link
                  key={p.id}
                  to={mode === 'hod' && p.status === 'submitted' ? `/hod-review?proposal=${p.id}` : `/proposals?open=${p.id}`}
                  className="flex items-center justify-between gap-3 px-4 py-2.5 transition hover:bg-slate-50"
                >
                  <div className="min-w-0">
                    <div className="truncate text-sm font-medium text-slate-800">{p.title}</div>
                    <div className="text-[11px] text-slate-500 tabular-nums">
                      {p.submitted_by_name} · {formatDate(p.updated_at)}
                    </div>
                  </div>
                  <StatusBadge status={p.status} />
                </Link>
              ))}
            </div>
          )}
        </section>

        {/* 4. Recent Activity */}
        <section className="panel overflow-hidden">
          <div className="flex items-center justify-between border-b border-borderline px-4 py-3">
            <h2 className="text-sm font-semibold text-slate-900">Recent Activity</h2>
            <Link to="/policies?tab=history" className="inline-flex items-center gap-1 text-xs font-medium text-navy-700 hover:underline">
              Full history <ArrowRight className="h-3 w-3" />
            </Link>
          </div>
          {sectionErr.activity ? (
            <div className="p-4 text-xs text-red-700">{sectionErr.activity}</div>
          ) : activity === null ? (
            <SkeletonRows rows={3} />
          ) : activity.length === 0 ? (
            <div className="px-4 py-8 text-center text-xs text-slate-500">No recent activity.</div>
          ) : (
            <div className="divide-y divide-slate-100">
              {activity.map((d) => (
                <div key={d.id} className="flex items-center justify-between gap-3 px-4 py-2.5">
                  <div className="min-w-0">
                    <div className="truncate text-sm text-slate-800">{d.title}</div>
                    <div className="text-[11px] text-slate-500">{d.actor_name || 'System'}</div>
                  </div>
                  <span className="shrink-0 text-[11px] text-slate-400 tabular-nums">
                    {formatDate(d.event_date)}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
