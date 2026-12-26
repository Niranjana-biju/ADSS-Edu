import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { GitBranch, Plus, Search } from 'lucide-react';
import { api } from '../api/client';
import { EmptyState, LoadingState, Modal, PageHeader, StatusBadge, formatDate } from '../components/ui/Primitives';
import { useToast } from '../context/ToastContext';
import type { Thread } from '../types';

export function ThreadsPage() {
  const toast = useToast();
  const [threads, setThreads] = useState<Thread[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [openModal, setOpenModal] = useState(false);
  const [form, setForm] = useState({ title: '', category: '', description: '' });
  const [saving, setSaving] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      setThreads(await api.listThreads({ search: search || undefined, status: statusFilter || undefined }));
    } catch (err: any) {
      toast.push(err.message, 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const t = setTimeout(load, search ? 250 : 0);
    return () => clearTimeout(t);
  }, [statusFilter, search]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      await api.createThread(form);
      toast.push('Administrative thread created.', 'success');
      setOpenModal(false);
      setForm({ title: '', category: '', description: '' });
      load();
    } catch (err: any) {
      toast.push(err.message, 'error');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div>
      <PageHeader
        title="Administrative Threads"
        subtitle="Group related meetings, issues, proposals, and approved policies under ongoing departmental matters."
        actions={
          <button onClick={() => setOpenModal(true)} className="btn-primary">
            <Plus className="h-4 w-4" /> New Thread
          </button>
        }
      />

      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1 max-w-md">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            className="input-field pl-9"
            placeholder="Search threads..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <select className="input-field w-full sm:w-44" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
          <option value="">All statuses</option>
          <option value="open">Open</option>
          <option value="closed">Closed</option>
        </select>
      </div>

      <div className="panel overflow-hidden">
        {loading ? (
          <LoadingState />
        ) : threads.length === 0 ? (
          <EmptyState
            icon={<GitBranch className="h-8 w-8" />}
            title="No threads yet"
            description="Create a thread such as 'Curriculum Restructuring' or 'LMS Adoption' to track decisions chronologically."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead>
                <tr>
                  <th className="th-cell">Code / Thread</th>
                  <th className="th-cell">Category</th>
                  <th className="th-cell text-center">Meetings</th>
                  <th className="th-cell text-center">Issues</th>
                  <th className="th-cell text-center">Proposals</th>
                  <th className="th-cell text-center">Policies</th>
                  <th className="th-cell">Status</th>
                  <th className="th-cell">Updated</th>
                </tr>
              </thead>
              <tbody>
                {threads.map((t) => (
                  <tr key={t.id} className="hover:bg-slate-50/70">
                    <td className="td-cell">
                      <Link to={`/threads/${t.id}`} className="font-medium text-navy-800 hover:underline">
                        <span className="mr-2 font-mono text-[11px] text-slate-500">{t.code}</span>
                        {t.title}
                      </Link>
                      {t.description && <div className="mt-0.5 text-xs text-slate-500 line-clamp-1">{t.description}</div>}
                    </td>
                    <td className="td-cell text-xs text-slate-600">{t.category || '—'}</td>
                    <td className="td-cell text-center tabular-nums text-xs">{t.meetings_count}</td>
                    <td className="td-cell text-center tabular-nums text-xs">{t.issues_count}</td>
                    <td className="td-cell text-center tabular-nums text-xs">{t.proposals_count}</td>
                    <td className="td-cell text-center tabular-nums text-xs font-medium text-emerald-700">{t.policies_count}</td>
                    <td className="td-cell"><StatusBadge status={t.status} /></td>
                    <td className="td-cell text-xs text-slate-500 tabular-nums whitespace-nowrap">{formatDate(t.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <Modal open={openModal} onClose={() => setOpenModal(false)} title="Create Administrative Thread">
        <form onSubmit={handleCreate} className="space-y-4">
          <div>
            <label className="label-text">Thread Title *</label>
            <input required className="input-field" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="e.g., Curriculum Restructuring" />
          </div>
          <div>
            <label className="label-text">Category</label>
            <input className="input-field" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} placeholder="e.g., Curriculum Design, Workload, Digital Transformation" />
          </div>
          <div>
            <label className="label-text">Description</label>
            <textarea rows={3} className="input-field" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setOpenModal(false)} className="btn-secondary">Cancel</button>
            <button type="submit" disabled={saving} className="btn-primary">{saving ? 'Creating...' : 'Create Thread'}</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
