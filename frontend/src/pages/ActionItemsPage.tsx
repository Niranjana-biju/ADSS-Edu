import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { AlertCircle, CheckSquare, Edit3, Lock, Plus, Search, StickyNote, Trash2 } from 'lucide-react';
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
  formatLabel,
} from '../components/ui/Primitives';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import type { ActionItem, ActionItemDetail, ActionItemStatus, IssuePriority, PersonalNote, User } from '../types';

type TabKey = 'my' | 'all' | 'overdue' | 'completed';
const PAGE_SIZE = 10;

export function ActionItemsPage() {
  const { user } = useAuth();
  const toast = useToast();
  const [searchParams, setSearchParams] = useSearchParams();

  const initialTab: TabKey =
    searchParams.get('overdue') === '1'
      ? 'overdue'
      : user?.role === 'hod'
      ? 'all'
      : 'my';

  const [tab, setTab] = useState<TabKey>(initialTab);
  const [items, setItems] = useState<ActionItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [searchInput, setSearchInput] = useState('');
  const [search, setSearch] = useState('');
  const [priorityFilter, setPriorityFilter] = useState('');

  const [users, setUsers] = useState<User[]>([]);
  const [detail, setDetail] = useState<ActionItemDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [noteText, setNoteText] = useState('');
  const [savingDetail, setSavingDetail] = useState(false);
  // Private personal notes linked to the currently open task
  const [taskNotes, setTaskNotes] = useState<PersonalNote[]>([]);
  const [newPrivateNote, setNewPrivateNote] = useState('');
  const [editingNoteId, setEditingNoteId] = useState<number | null>(null);
  const [savingPrivateNote, setSavingPrivateNote] = useState(false);

  const [openModal, setOpenModal] = useState(false);
  const [form, setForm] = useState({
    task_description: '',
    owner_user_id: '',
    priority: 'medium' as IssuePriority,
    due_date: '',
  });

  useEffect(() => {
    api.listUsers().then(setUsers).catch(() => setUsers([]));
  }, []);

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
      const res = await api.listActionItemsPaged({
        search: search || undefined,
        priority: priorityFilter || undefined,
        scope: tab === 'my' ? 'my' : 'all',
        overdue_only: tab === 'overdue',
        status: tab === 'completed' ? 'completed' : undefined,
        limit: PAGE_SIZE,
        offset: (page - 1) * PAGE_SIZE,
      });
      setItems(res.items);
      setTotal(res.total);
    } catch (err: any) {
      toast.push(err.message, 'error');
    } finally {
      setLoading(false);
    }
  }, [search, priorityFilter, tab, page, toast]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    const openId = Number(searchParams.get('open'));
    if (openId) openDetail(openId);
  }, []);

  const openDetail = async (itemId: number) => {
    setDetailLoading(true);
    setDetail(null);
    setNoteText('');
    setTaskNotes([]);
    setNewPrivateNote('');
    setEditingNoteId(null);
    try {
      const isFaculty = user?.role === 'faculty';
      const [d, pNotes] = await Promise.all([
        api.getActionItem(itemId),
        isFaculty ? api.listNotes({ action_item_id: itemId }).catch(() => [] as PersonalNote[]) : Promise.resolve([] as PersonalNote[]),
      ]);
      setDetail(d);
      setNoteText(d.progress_notes || '');
      setTaskNotes(pNotes);
    } catch (err: any) {
      toast.push(err.message, 'error');
    } finally {
      setDetailLoading(false);
    }
  };

  const handleSavePrivateNote = async () => {
    if (!detail || !newPrivateNote.trim()) return;
    setSavingPrivateNote(true);
    try {
      if (editingNoteId !== null) {
        const updated = await api.updateNote(editingNoteId, { content: newPrivateNote.trim() });
        setTaskNotes((prev) => prev.map((n) => (n.id === editingNoteId ? updated : n)));
        setEditingNoteId(null);
        toast.push('Private note updated.', 'success');
      } else {
        const created = await api.createNote({
          content: newPrivateNote.trim(),
          action_item_id: detail.id,
        });
        setTaskNotes((prev) => [created, ...prev]);
        toast.push('Private note saved.', 'success');
      }
      setNewPrivateNote('');
    } catch (err: any) {
      toast.push(err.message, 'error');
    } finally {
      setSavingPrivateNote(false);
    }
  };

  const handleDeletePrivateNote = async (noteId: number) => {
    try {
      await api.deleteNote(noteId);
      setTaskNotes((prev) => prev.filter((n) => n.id !== noteId));
      toast.push('Private note deleted.', 'success');
    } catch (err: any) {
      toast.push(err.message, 'error');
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

  const updateStatus = async (itemId: number, status: ActionItemStatus) => {
    try {
      const updated = await api.updateActionItem(itemId, { status });
      setItems((prev) => prev.map((a) => (a.id === itemId ? updated : a)));
      if (detail && detail.id === itemId) setDetail(updated);
      toast.push('Task status updated.', 'success');
      if (tab === 'completed' || tab === 'overdue') load();
    } catch (err: any) {
      toast.push(err.message, 'error');
    }
  };

  const saveNotes = async () => {
    if (!detail) return;
    setSavingDetail(true);
    try {
      const updated = await api.updateActionItem(detail.id, { progress_notes: noteText });
      setDetail(updated);
      setItems((prev) => prev.map((a) => (a.id === detail.id ? updated : a)));
      toast.push('Progress notes saved.', 'success');
    } catch (err: any) {
      toast.push(err.message, 'error');
    } finally {
      setSavingDetail(false);
    }
  };

  const handleReassign = async (newOwnerId: string) => {
    if (!detail || !newOwnerId) return;
    try {
      const updated = await api.updateActionItem(detail.id, {
        owner_user_id: Number(newOwnerId),
        change_note: 'Reassigned by HOD',
      });
      setDetail(updated);
      setItems((prev) => prev.map((a) => (a.id === detail.id ? updated : a)));
      toast.push(`Task reassigned to ${updated.owner_name}.`, 'success');
    } catch (err: any) {
      toast.push(err.message, 'error');
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.createActionItem({
        task_description: form.task_description,
        owner_user_id: form.owner_user_id ? Number(form.owner_user_id) : undefined,
        priority: form.priority,
        due_date: form.due_date || null,
        status: 'not_started',
      });
      toast.push('Action item added.', 'success');
      setOpenModal(false);
      setForm({ task_description: '', owner_user_id: '', priority: 'medium', due_date: '' });
      load();
    } catch (err: any) {
      toast.push(err.message, 'error');
    }
  };

  const tabs: Array<{ key: TabKey; label: string }> = [
    { key: 'my', label: 'My Tasks' },
    { key: 'all', label: 'All Tasks' },
    { key: 'overdue', label: 'Overdue' },
    { key: 'completed', label: 'Completed' },
  ];

  return (
    <div>
      <PageHeader
        title="Action Items"
        subtitle="Manage assigned tasks. Only the assigned owner or the HOD can update task progress."
        actions={
          <button onClick={() => setOpenModal(true)} className="btn-primary">
            <Plus className="h-4 w-4" /> Add Task
          </button>
        }
      />

      <div className="mb-4 flex flex-col gap-3 border-b border-borderline sm:flex-row sm:items-center sm:justify-between">
        <div className="flex gap-5 overflow-x-auto">
          {tabs.map((t) => (
            <button
              key={t.key}
              onClick={() => {
                setPage(1);
                setTab(t.key);
              }}
              className={`whitespace-nowrap border-b-2 pb-2.5 text-sm font-medium transition ${
                tab === t.key
                  ? 'border-navy-800 text-navy-900'
                  : 'border-transparent text-slate-500 hover:text-slate-800'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2 pb-2">
          <div className="relative w-56">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
            <input
              className="input-field py-1.5 pl-8 text-xs"
              placeholder="Search tasks or owner..."
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
            />
          </div>
          <select
            className="input-field w-32 py-1.5 text-xs"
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
      </div>

      <div className="panel overflow-hidden">
        {loading ? (
          <SkeletonRows rows={6} />
        ) : items.length === 0 ? (
          <EmptyState
            icon={<CheckSquare className="h-8 w-8" />}
            title={tab === 'my' ? 'No tasks assigned to you' : 'No tasks found'}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead>
                <tr>
                  <th className="th-cell">Task Title</th>
                  <th className="th-cell">Assigned Owner</th>
                  <th className="th-cell">Due Date</th>
                  <th className="th-cell">Priority</th>
                  <th className="th-cell">Status</th>
                </tr>
              </thead>
              <tbody>
                {items.map((a) => (
                  <tr
                    key={a.id}
                    onClick={() => openDetail(a.id)}
                    className={`cursor-pointer transition ${
                      a.is_overdue ? 'bg-red-50/35 hover:bg-red-50/60' : 'hover:bg-slate-50/80'
                    }`}
                  >
                    <td className="td-cell max-w-md">
                      <div className="truncate font-medium text-slate-800">{a.task_description}</div>
                    </td>
                    <td className="td-cell text-xs text-slate-600 whitespace-nowrap">
                      {a.owner_name || 'Unassigned'}
                    </td>
                    <td className="td-cell text-xs whitespace-nowrap tabular-nums">
                      <span
                        className={`inline-flex items-center gap-1 ${
                          a.is_overdue ? 'font-semibold text-red-700' : 'text-slate-600'
                        }`}
                      >
                        {a.is_overdue && <AlertCircle className="h-3.5 w-3.5" />}
                        {formatDate(a.due_date || a.due_date_text)}
                      </span>
                    </td>
                    <td className="td-cell">
                      <StatusBadge status={a.priority} />
                    </td>
                    <td className="td-cell whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                      {a.can_edit ? (
                        <select
                          value={a.status === 'pending' || a.status === 'overdue' ? 'not_started' : a.status}
                          onChange={(e) => updateStatus(a.id, e.target.value as ActionItemStatus)}
                          className="rounded border border-borderline bg-white px-2 py-1 text-xs font-medium text-slate-700 focus:border-navy-600 focus:outline-none"
                        >
                          <option value="not_started">Not Started</option>
                          <option value="in_progress">In Progress</option>
                          <option value="blocked">Blocked</option>
                          <option value="completed">Completed</option>
                        </select>
                      ) : (
                        <span
                          className="inline-flex items-center gap-1.5"
                          title="Read-only: only the assigned owner or HOD can update this task."
                        >
                          <StatusBadge status={a.status} />
                          <Lock className="h-3 w-3 text-slate-400" />
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Pagination page={page} pageSize={PAGE_SIZE} total={total} onPageChange={setPage} />
      </div>

      {/* Task Detail & Audit History Drawer */}
      <Drawer
        open={detailLoading || !!detail}
        onClose={closeDetail}
        title={detail ? 'Action Item Details' : 'Loading task...'}
        subtitle={detail ? `Owner: ${detail.owner_name || 'Unassigned'} · Due ${formatDate(detail.due_date || detail.due_date_text)}` : undefined}
      >
        {detailLoading || !detail ? (
          <LoadingState label="Loading task history..." />
        ) : (
          <div className="space-y-5 text-sm">
            <div>
              <div className="flex flex-wrap items-center gap-2 mb-2">
                <StatusBadge status={detail.priority} />
                <StatusBadge status={detail.status} />
                {detail.is_overdue && <StatusBadge status="overdue" label="Overdue" />}
              </div>
              <p className="text-sm font-medium leading-relaxed text-slate-900">{detail.task_description}</p>
            </div>

            <div className="grid grid-cols-2 gap-3 rounded-md border border-borderline bg-slate-50/70 p-3 text-xs">
              <div>
                <div className="text-slate-400">Source Meeting</div>
                <div className="mt-0.5 font-medium text-slate-700">{detail.meeting_title || 'Manual Entry'}</div>
              </div>
              <div>
                <div className="text-slate-400">Linked Issue</div>
                <div className="mt-0.5 font-medium text-slate-700">{detail.issue_code || '—'}</div>
              </div>
            </div>

            {/* Ownership controls */}
            {detail.can_edit ? (
              <div className="space-y-3 rounded-md border border-borderline p-4">
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <label className="label-text">Status</label>
                    <select
                      className="input-field py-1.5 text-xs"
                      value={detail.status === 'pending' || detail.status === 'overdue' ? 'not_started' : detail.status}
                      onChange={(e) => updateStatus(detail.id, e.target.value as ActionItemStatus)}
                    >
                      <option value="not_started">Not Started</option>
                      <option value="in_progress">In Progress</option>
                      <option value="blocked">Blocked</option>
                      <option value="completed">Completed</option>
                    </select>
                  </div>
                  {detail.can_reassign && (
                    <div>
                      <label className="label-text">Reassign Owner (HOD)</label>
                      <select
                        className="input-field py-1.5 text-xs"
                        value={detail.owner_user_id || ''}
                        onChange={(e) => handleReassign(e.target.value)}
                      >
                        <option value="">{detail.owner_name || 'Unassigned'}</option>
                        {users.map((u) => (
                          <option key={u.id} value={u.id}>
                            {u.full_name} ({u.role.toUpperCase()})
                          </option>
                        ))}
                      </select>
                    </div>
                  )}
                </div>

                <div>
                  <label className="label-text">Progress Notes</label>
                  <textarea
                    rows={3}
                    className="input-field text-xs"
                    value={noteText}
                    onChange={(e) => setNoteText(e.target.value)}
                    placeholder="Add progress updates or blockers..."
                  />
                </div>
                <div className="flex justify-end">
                  <button onClick={saveNotes} disabled={savingDetail} className="btn-primary py-1.5 px-3 text-xs">
                    {savingDetail ? 'Saving...' : 'Save Notes'}
                  </button>
                </div>
              </div>
            ) : (
              <div className="flex items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs text-slate-600">
                <Lock className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                <span>Read-only view. Only <strong>{detail.owner_name || 'the assigned owner'}</strong> or the HOD can update this task.</span>
              </div>
            )}

            {/* Private Personal Notes (FACULTY ONLY — completely hidden from HOD) */}
            {user?.role === 'faculty' && (
              <div className="rounded-2xl border border-[#E3EAED] bg-[#F4F6F8] p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-[#5C7C89]">
                    <StickyNote className="h-3.5 w-3.5" /> My Private Notes
                  </h3>
                  <span className="inline-flex items-center gap-1 text-[10px] text-[#5C7C89]">
                    <Lock className="h-2.5 w-2.5" /> Only visible to you
                  </span>
                </div>
                <div className="flex flex-col gap-2">
                  <textarea
                    rows={2}
                    className="input-field text-xs bg-white"
                    value={newPrivateNote}
                    onChange={(e) => setNewPrivateNote(e.target.value)}
                    placeholder="Add a personal reminder for this task..."
                  />
                  <div className="flex justify-end gap-2">
                    {editingNoteId !== null && (
                      <button
                        type="button"
                        onClick={() => {
                          setEditingNoteId(null);
                          setNewPrivateNote('');
                        }}
                        className="btn-secondary py-1 px-2.5 text-xs"
                      >
                        Cancel
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={savingPrivateNote || !newPrivateNote.trim()}
                      onClick={handleSavePrivateNote}
                      className="btn-primary py-1 px-3 text-xs"
                    >
                      {savingPrivateNote ? 'Saving...' : editingNoteId !== null ? 'Update Note' : 'Save Note'}
                    </button>
                  </div>
                </div>
                {taskNotes.length > 0 && (
                  <div className="space-y-2 border-t border-[#DCE5E9] pt-2.5">
                    {taskNotes.map((n) => (
                      <div key={n.id} className="rounded-xl border border-[#E3EAED] bg-white p-2.5 text-xs">
                        <p className="whitespace-pre-wrap text-[#242424]">{n.content}</p>
                        <div className="mt-1.5 flex items-center justify-between text-[10px] text-[#5C7C89]">
                          <span className="tabular-nums">{formatDate(n.updated_at)}</span>
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() => {
                                setEditingNoteId(n.id);
                                setNewPrivateNote(n.content);
                              }}
                              className="inline-flex items-center gap-0.5 hover:text-[#1F4959]"
                            >
                              <Edit3 className="h-3 w-3" /> Edit
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDeletePrivateNote(n.id)}
                              className="inline-flex items-center gap-0.5 hover:text-red-700"
                            >
                              <Trash2 className="h-3 w-3" /> Delete
                            </button>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* Audit History */}
            <div>
              <h3 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                Change History ({detail.history.length})
              </h3>
              {detail.history.length === 0 ? (
                <p className="mt-1.5 text-xs text-slate-400">No status changes recorded yet.</p>
              ) : (
                <div className="mt-2 space-y-2.5 border-l border-borderline pl-3">
                  {detail.history.map((h) => (
                    <div key={h.id} className="text-xs">
                      <div className="font-medium text-slate-800">
                        {h.event_type === 'status_changed'
                          ? `${formatLabel(h.previous_status)} → ${formatLabel(h.new_status)}`
                          : h.event_type === 'reassigned'
                          ? `Reassigned: ${h.previous_owner || 'Unassigned'} → ${h.new_owner || 'Unassigned'}`
                          : formatLabel(h.event_type)}
                      </div>
                      {h.notes && <p className="mt-0.5 text-slate-600">{h.notes}</p>}
                      <div className="text-[11px] text-slate-400 tabular-nums">
                        {h.changed_by_name} · {formatDate(h.created_at)}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </Drawer>

      {/* Add Task Modal */}
      <Modal open={openModal} onClose={() => setOpenModal(false)} title="Add Action Item">
        <form onSubmit={handleCreate} className="space-y-4">
          <div>
            <label className="label-text">Task Title *</label>
            <textarea
              required
              rows={3}
              className="input-field"
              value={form.task_description}
              onChange={(e) => setForm({ ...form, task_description: e.target.value })}
            />
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            {user?.role === 'hod' && (
              <div>
                <label className="label-text">Assign Owner</label>
                <select
                  className="input-field"
                  value={form.owner_user_id}
                  onChange={(e) => setForm({ ...form, owner_user_id: e.target.value })}
                >
                  <option value="">Unassigned</option>
                  {users.map((u) => (
                    <option key={u.id} value={u.id}>{u.full_name}</option>
                  ))}
                </select>
              </div>
            )}
            <div>
              <label className="label-text">Priority</label>
              <select
                className="input-field"
                value={form.priority}
                onChange={(e) => setForm({ ...form, priority: e.target.value as IssuePriority })}
              >
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
                <option value="critical">Critical</option>
              </select>
            </div>
            <div>
              <label className="label-text">Due Date</label>
              <input
                type="date"
                className="input-field"
                value={form.due_date}
                onChange={(e) => setForm({ ...form, due_date: e.target.value })}
              />
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setOpenModal(false)} className="btn-secondary">Cancel</button>
            <button type="submit" className="btn-primary">Create Task</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
