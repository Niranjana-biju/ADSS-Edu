import React, { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Edit3, Lock, Plus, Search, StickyNote, Trash2 } from 'lucide-react';
import { api } from '../api/client';
import { EmptyState, Modal, PageHeader, SkeletonRows, formatDate } from '../components/ui/Primitives';
import { useToast } from '../context/ToastContext';
import type { ActionItem, PersonalNote } from '../types';

export function MyNotesPage() {
  const toast = useToast();
  const [notes, setNotes] = useState<PersonalNote[]>([]);
  const [tasks, setTasks] = useState<ActionItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<PersonalNote | null>(null);
  const [title, setTitle] = useState('');
  const [content, setContent] = useState('');
  const [actionItemId, setActionItemId] = useState('');
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.listNotes({ search: search.trim() || undefined });
      setNotes(data);
    } catch (err: any) {
      toast.push(err.message || 'Failed to load notes', 'error');
    } finally {
      setLoading(false);
    }
  }, [search, toast]);

  useEffect(() => {
    const t = setTimeout(load, search ? 200 : 0);
    return () => clearTimeout(t);
  }, [load, search]);

  const openNew = async () => {
    setEditing(null);
    setTitle('');
    setContent('');
    setActionItemId('');
    setModalOpen(true);
    if (tasks.length === 0) {
      try {
        const res = await api.listActionItemsPaged({ scope: 'my', limit: 50, offset: 0 });
        setTasks(res.items);
      } catch {
        // ignore lookup error
      }
    }
  };

  const openEdit = (n: PersonalNote) => {
    setEditing(n);
    setTitle(n.title || '');
    setContent(n.content);
    setActionItemId(n.action_item_id ? String(n.action_item_id) : '');
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!content.trim()) return;
    setSaving(true);
    try {
      if (editing) {
        await api.updateNote(editing.id, { title: title.trim() || null, content: content.trim() });
        toast.push('Note updated.', 'success');
      } else {
        await api.createNote({
          title: title.trim() || null,
          content: content.trim(),
          action_item_id: actionItemId ? Number(actionItemId) : null,
        });
        toast.push('Note saved.', 'success');
      }
      setModalOpen(false);
      load();
    } catch (err: any) {
      toast.push(err.message, 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (id: number) => {
    if (!window.confirm('Delete this private note?')) return;
    try {
      await api.deleteNote(id);
      setNotes((prev) => prev.filter((n) => n.id !== id));
      toast.push('Note deleted.', 'success');
    } catch (err: any) {
      toast.push(err.message, 'error');
    }
  };

  return (
    <div>
      <PageHeader
        title="My Notes"
        subtitle="Private reminders and observations visible only to you — hidden from peers and HOD."
        actions={
          <button onClick={openNew} className="btn-accent">
            <Plus className="h-4 w-4" /> New Note
          </button>
        }
      />

      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="relative w-full max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#999999]" />
          <input
            className="input-field pl-9"
            placeholder="Search your notes..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-full bg-[#F4F6F8] border border-[#E3EAED] px-3 py-1 text-[11px] font-medium text-[#5C7C89]">
          <Lock className="h-3 w-3" /> Private to your account
        </span>
      </div>

      {loading ? (
        <div className="panel"><SkeletonRows rows={4} /></div>
      ) : notes.length === 0 ? (
        <div className="panel">
          <EmptyState
            icon={<StickyNote className="h-8 w-8" />}
            title="No private notes yet"
            description="Save quick reminders here or inside any assigned Action Item."
            action={
              <button onClick={openNew} className="btn-primary">
                <Plus className="h-4 w-4" /> Add your first note
              </button>
            }
          />
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {notes.map((n) => (
            <div key={n.id} className="flex flex-col rounded-2xl border border-[#E3EAED] bg-[#F4F6F8] p-5 transition hover:border-[#C5D6DC] hover:bg-[#EEF3F5]">
              <div className="flex items-start justify-between gap-2">
                <h3 className="text-sm font-semibold text-[#242424] line-clamp-1">
                  {n.title || 'Untitled note'}
                </h3>
                <div className="flex shrink-0 items-center gap-1">
                  <button
                    onClick={() => openEdit(n)}
                    className="rounded-lg p-1.5 text-[#5C7C89] hover:bg-white hover:text-[#1F4959]"
                    title="Edit note"
                  >
                    <Edit3 className="h-3.5 w-3.5" />
                  </button>
                  <button
                    onClick={() => handleDelete(n.id)}
                    className="rounded-lg p-1.5 text-[#5C7C89] hover:bg-white hover:text-red-700"
                    title="Delete note"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
              <p className="mt-2 flex-1 whitespace-pre-wrap text-sm leading-relaxed text-[#242424]/85">
                {n.content}
              </p>
              <div className="mt-4 flex items-center justify-between gap-2 border-t border-[#DCE5E9] pt-3 text-[11px] text-[#5C7C89]">
                {n.action_item_id ? (
                  <Link
                    to={`/action-items?open=${n.action_item_id}`}
                    className="truncate font-medium text-[#1F4959] hover:underline"
                  >
                    Task: {n.action_item_title || `#${n.action_item_id}`}
                  </Link>
                ) : (
                  <span>General reminder</span>
                )}
                <span className="shrink-0 tabular-nums">{formatDate(n.updated_at)}</span>
              </div>
            </div>
          ))}
        </div>
      )}

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title={editing ? 'Edit Private Note' : 'New Private Note'}>
        <form onSubmit={handleSave} className="space-y-4">
          <div>
            <label className="label-text">Title (optional)</label>
            <input className="input-field" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Short reminder title" />
          </div>
          {!editing && (
            <div>
              <label className="label-text">Link to Action Item (optional)</label>
              <select className="input-field" value={actionItemId} onChange={(e) => setActionItemId(e.target.value)}>
                <option value="">No linked task</option>
                {tasks.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.task_description.slice(0, 70)}
                  </option>
                ))}
              </select>
            </div>
          )}
          <div>
            <label className="label-text">Note *</label>
            <textarea
              required
              rows={5}
              className="input-field"
              value={content}
              onChange={(e) => setContent(e.target.value)}
              placeholder="Write your private reminder or observation..."
            />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setModalOpen(false)} className="btn-secondary">Cancel</button>
            <button type="submit" disabled={saving} className="btn-accent">
              {saving ? 'Saving...' : 'Save Note'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
