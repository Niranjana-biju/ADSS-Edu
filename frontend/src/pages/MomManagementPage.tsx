import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { AlertCircle, Eye, FileText, Loader2, Search, Trash2, Upload } from 'lucide-react';
import { api } from '../api/client';
import {
  EmptyState,
  Modal,
  PageHeader,
  Pagination,
  SkeletonRows,
  StatusBadge,
  formatBytes,
  formatDate,
} from '../components/ui/Primitives';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import type { MomListItem } from '../types';

const PAGE_SIZE = 10;

export function MomManagementPage() {
  const { user } = useAuth();
  const isFaculty = user?.role === 'faculty';
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const toast = useToast();

  const [moms, setMoms] = useState<MomListItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [searchInput, setSearchInput] = useState('');
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');

  const [uploadOpen, setUploadOpen] = useState(isFaculty && searchParams.get('upload') === '1');
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [titleHint, setTitleHint] = useState('');
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);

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

  const loadMoms = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const res = await api.listMomsPaged({
        search: search || undefined,
        status: statusFilter || undefined,
        limit: PAGE_SIZE,
        offset: (page - 1) * PAGE_SIZE,
      });
      setMoms(res.items);
      setTotal(res.total);
    } catch (err: any) {
      if (!silent) toast.push(err.message || 'Failed to load MOM documents', 'error');
    } finally {
      if (!silent) setLoading(false);
    }
  }, [search, statusFilter, page, toast]);

  useEffect(() => {
    loadMoms();
  }, [loadMoms]);

  // Poll only while any MOM has an active background extraction job
  useEffect(() => {
    const hasActiveJob = moms.some(
      (m) => m.job_status === 'queued' || m.job_status === 'extracting'
    );
    if (!hasActiveJob) return;
    const interval = setInterval(() => loadMoms(true), 4000);
    return () => clearInterval(interval);
  }, [moms, loadMoms]);

  const closeUpload = () => {
    setUploadOpen(false);
    setSelectedFile(null);
    setTitleHint('');
    setUploadError(null);
    if (searchParams.get('upload')) {
      searchParams.delete('upload');
      setSearchParams(searchParams, { replace: true });
    }
  };

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFile) {
      setUploadError('Please select a PDF or DOCX file.');
      return;
    }
    setUploadError(null);
    setUploading(true);
    try {
      // Queue extraction as background job so users can navigate freely
      const doc = await api.uploadMom(selectedFile, titleHint.trim() || undefined, true);
      toast.push(
        `Uploaded ${doc.original_filename}. Extraction queued in the background (${doc.meeting_count} meeting(s) detected).`,
        'success'
      );
      closeUpload();
      loadMoms();
      navigate(`/moms/${doc.id}`);
    } catch (err: any) {
      setUploadError(err.message || 'Upload failed.');
    } finally {
      setUploading(false);
    }
  };

  const handleDelete = async (m: MomListItem) => {
    if (!window.confirm(`Delete '${m.original_filename}'? This cannot be undone.`)) return;
    try {
      await api.deleteMom(m.id);
      toast.push('Document deleted.', 'success');
      loadMoms();
    } catch (err: any) {
      toast.push(err.message || 'Could not delete document.', 'error');
    }
  };

  const displayStatus = (m: MomListItem) => {
    if (m.is_verified) return 'verified';
    if (m.job_status === 'queued') return 'queued';
    if (m.job_status === 'extracting') return 'extracting';
    if (m.job_status === 'review_required') return 'review_required';
    if (m.job_status === 'failed') return 'failed';
    return m.extraction_status;
  };

  return (
    <div>
      <PageHeader
        title="MOM Documents"
        subtitle={
          isFaculty
            ? 'Upload PDF or DOCX Minutes of Meetings. Extraction runs in the background so you can keep working.'
            : 'View-only departmental archive of uploaded and verified Minutes of Meetings.'
        }
        actions={
          isFaculty ? (
            <button onClick={() => setUploadOpen(true)} className="btn-accent">
              <Upload className="h-4 w-4" />
              Upload MOM
            </button>
          ) : (
            <span className="rounded-full bg-[#EEEEEE] px-3 py-1 text-xs font-medium text-[#555555]">
              HOD View-Only Access
            </span>
          )
        }
      />

      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1 max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#999999]" />
          <input
            type="text"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Search by document name or uploader..."
            className="input-field pl-9"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => {
            setPage(1);
            setStatusFilter(e.target.value);
          }}
          className="input-field w-full sm:w-52"
        >
          <option value="">All statuses</option>
          <option value="processing">Extracting / Queued</option>
          <option value="awaiting_verification">Review Required</option>
          <option value="verified">Completed / Verified</option>
          <option value="manual_entry">Manual Entry</option>
          <option value="failed">Failed</option>
        </select>
      </div>

      <div className="panel overflow-hidden">
        {loading ? (
          <SkeletonRows rows={5} />
        ) : moms.length === 0 ? (
          <EmptyState
            icon={<FileText className="h-8 w-8" />}
            title="No MOM documents found"
            description={
              isFaculty
                ? 'Upload a PDF or DOCX file to begin background multi-meeting extraction.'
                : 'No departmental MOM documents have been uploaded yet.'
            }
            action={
              isFaculty ? (
                <button onClick={() => setUploadOpen(true)} className="btn-accent">
                  <Upload className="h-4 w-4" /> Upload MOM
                </button>
              ) : undefined
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead>
                <tr>
                  <th className="th-cell">Document Name</th>
                  <th className="th-cell text-center">Meetings</th>
                  <th className="th-cell">Uploaded By</th>
                  <th className="th-cell">Upload Date</th>
                  <th className="th-cell">Extraction Status</th>
                  <th className="th-cell text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {moms.map((m) => {
                  const activeJob = m.job_status === 'queued' || m.job_status === 'extracting';
                  const pct =
                    m.job_total_meetings && m.job_total_meetings > 0
                      ? Math.round(((m.job_current_meeting || 0) / m.job_total_meetings) * 100)
                      : 0;
                  return (
                    <tr key={m.id} className="transition hover:bg-[#FAFAFA]">
                      <td className="td-cell">
                        <Link to={`/moms/${m.id}`} className="font-medium text-[#1F4959] hover:underline">
                          {m.original_filename}
                        </Link>
                        {activeJob && (
                          <div className="mt-2 max-w-xs space-y-1">
                            <div className="flex items-center justify-between text-[11px] text-[#777777]">
                              <span className="truncate">{m.job_progress_message || 'Processing...'}</span>
                              <span className="ml-2 shrink-0 tabular-nums">
                                {m.job_current_meeting || 0}/{m.job_total_meetings || m.meeting_count}
                              </span>
                            </div>
                            <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#EEEEEE]">
                              <div
                                className="h-full rounded-full bg-[#1F4959] transition-all duration-500"
                                style={{ width: `${Math.max(pct, 8)}%` }}
                              />
                            </div>
                          </div>
                        )}
                      </td>
                      <td className="td-cell text-center text-xs tabular-nums text-[#555555]">
                        {m.meeting_count}
                      </td>
                      <td className="td-cell text-xs text-[#555555] whitespace-nowrap">
                        {m.uploaded_by_name || '—'}
                      </td>
                      <td className="td-cell text-xs text-[#555555] tabular-nums whitespace-nowrap">
                        {formatDate(m.created_at)}
                      </td>
                      <td className="td-cell">
                        <StatusBadge status={displayStatus(m)} />
                      </td>
                      <td className="td-cell text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          <Link to={`/moms/${m.id}`} className="btn-secondary px-2.5 py-1 text-xs">
                            <Eye className="h-3.5 w-3.5" />
                            {m.is_verified || !isFaculty ? 'View' : 'Review'}
                          </Link>
                          {isFaculty && !m.is_verified && (
                            <button
                              onClick={() => handleDelete(m)}
                              className="btn-danger px-2 py-1 text-xs"
                              title="Delete document"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <Pagination page={page} pageSize={PAGE_SIZE} total={total} onPageChange={setPage} />
      </div>

      {isFaculty && (
        <Modal
          open={uploadOpen}
          onClose={closeUpload}
          title="Upload Minutes of Meeting"
          subtitle="Extraction runs in the background so you can continue navigating the portal."
        >
          <form onSubmit={handleUpload} className="space-y-4">
            {uploadError && (
              <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
                <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span>{uploadError}</span>
              </div>
            )}

            <div>
              <label className="label-text">Document File (.pdf or .docx)</label>
              <label className="flex cursor-pointer flex-col items-center justify-center rounded-2xl border border-dashed border-[#C5D6DC] bg-[#F7F9FA] px-4 py-8 text-center transition hover:border-[#1F4959] hover:bg-[#EEF4F6]">
                <Upload className="h-6 w-6 text-[#777777]" />
                <span className="mt-2 text-sm font-medium text-[#242424]">
                  {selectedFile ? selectedFile.name : 'Click to select a PDF or DOCX file'}
                </span>
                <span className="mt-0.5 text-xs text-[#777777]">
                  {selectedFile ? formatBytes(selectedFile.size) : 'Multi-meeting documents are segmented automatically.'}
                </span>
                <input
                  type="file"
                  accept=".pdf,.docx"
                  className="sr-only"
                  onChange={(e) => {
                    setSelectedFile(e.target.files?.[0] || null);
                    setUploadError(null);
                  }}
                />
              </label>
            </div>

            <div>
              <label className="label-text" htmlFor="title-hint">
                Document Label (optional)
              </label>
              <input
                id="title-hint"
                type="text"
                value={titleHint}
                onChange={(e) => setTitleHint(e.target.value)}
                placeholder="e.g., Odd Semester Departmental MOMs"
                className="input-field"
              />
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={closeUpload} className="btn-secondary" disabled={uploading}>
                Cancel
              </button>
              <button type="submit" className="btn-accent" disabled={uploading || !selectedFile}>
                {uploading ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" /> Uploading...
                  </>
                ) : (
                  <>
                    <Upload className="h-4 w-4" /> Upload & Queue Extraction
                  </>
                )}
              </button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}
