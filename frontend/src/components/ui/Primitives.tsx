import React from 'react';
import { ChevronLeft, ChevronRight, Loader2, X } from 'lucide-react';

export function formatLabel(value?: string | null): string {
  if (!value) return '—';
  return value.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());
}

export function formatDate(value?: string | null): string {
  if (!value) return 'Not specified';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

const STATUS_STYLES: Record<string, string> = {
  // General / Issues
  open: 'bg-[#F4F6F8] text-[#242424] border-[#DCE5E9]',
  in_review: 'bg-[#EEF4F6] text-[#1F4959] border-[#C5D6DC]',
  in_progress: 'bg-amber-50 text-amber-800 border-amber-200/80',
  resolved: 'bg-[#EEF4F6] text-[#1F4959] border-[#B6CDD5]',
  closed: 'bg-[#F4F6F8] text-[#5C7C89] border-[#E3EAED]',
  // Proposals
  draft: 'bg-[#F4F6F8] text-[#5C7C89] border-[#E3EAED]',
  submitted: 'bg-[#EEF4F6] text-[#001625] border-[#C5D6DC]',
  changes_requested: 'bg-amber-50 text-amber-800 border-amber-200/80',
  approved: 'bg-[#1F4959]/10 text-[#1F4959] border-[#1F4959]/25',
  rejected: 'bg-red-50 text-red-700 border-red-200/80',
  // MOM Extraction & Job States
  uploaded: 'bg-[#F4F6F8] text-[#5C7C89] border-[#E3EAED]',
  queued: 'bg-[#F4F6F8] text-[#1F4959] border-[#C5D6DC]',
  processing: 'bg-[#EEF4F6] text-[#1F4959] border-[#B6CDD5]',
  extracting: 'bg-[#EEF4F6] text-[#1F4959] border-[#B6CDD5]',
  review_required: 'bg-amber-50 text-amber-800 border-amber-200/80',
  awaiting_verification: 'bg-amber-50 text-amber-800 border-amber-200/80',
  verified: 'bg-[#1F4959]/10 text-[#1F4959] border-[#1F4959]/25',
  failed: 'bg-red-50 text-red-700 border-red-200/80',
  manual_entry: 'bg-amber-50 text-amber-900 border-amber-200/80',
  // Action items
  not_started: 'bg-[#F4F6F8] text-[#5C7C89] border-[#DCE5E9]',
  pending: 'bg-[#F4F6F8] text-[#5C7C89] border-[#DCE5E9]',
  blocked: 'bg-red-50 text-red-700 border-red-200/80',
  completed: 'bg-[#1F4959]/10 text-[#1F4959] border-[#1F4959]/25',
  overdue: 'bg-red-50 text-red-700 border-red-200/80',
  cancelled: 'bg-[#F4F6F8] text-[#5C7C89] border-[#E3EAED]',
  // Decisions
  suggestion: 'bg-[#F4F6F8] text-[#5C7C89] border-[#E3EAED]',
  discussion: 'bg-[#F4F6F8] text-[#5C7C89] border-[#E3EAED]',
  approved_in_principle: 'bg-amber-50 text-amber-800 border-amber-200/80',
  deferred: 'bg-[#F4F6F8] text-[#5C7C89] border-[#E3EAED]',
  // Priorities
  low: 'bg-[#F4F6F8] text-[#5C7C89] border-[#E3EAED]',
  medium: 'bg-[#EEF4F6] text-[#1F4959] border-[#C5D6DC]',
  high: 'bg-amber-50 text-amber-800 border-amber-200/80',
  critical: 'bg-red-50 text-red-700 border-red-200/80',
};

const DOT_COLORS: Record<string, string> = {
  approved: 'bg-[#1F4959]',
  verified: 'bg-[#1F4959]',
  resolved: 'bg-[#1F4959]',
  completed: 'bg-[#1F4959]',
  processing: 'bg-[#1F4959]',
  extracting: 'bg-[#1F4959]',
  submitted: 'bg-[#001625]',
  in_review: 'bg-[#1F4959]',
  queued: 'bg-[#5C7C89]',
  in_progress: 'bg-amber-500',
  changes_requested: 'bg-amber-500',
  awaiting_verification: 'bg-amber-500',
  review_required: 'bg-amber-500',
  manual_entry: 'bg-amber-600',
  approved_in_principle: 'bg-amber-500',
  high: 'bg-amber-500',
  rejected: 'bg-red-600',
  blocked: 'bg-red-600',
  failed: 'bg-red-600',
  overdue: 'bg-red-600',
  critical: 'bg-red-600',
};

export function StatusBadge({ status, label }: { status: string; label?: string }) {
  const cls = STATUS_STYLES[status] || 'bg-[#F4F6F8] text-[#242424] border-[#E3EAED]';
  const dot = DOT_COLORS[status] || 'bg-[#5C7C89]';
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${cls}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${dot}`} />
      {label || formatLabel(status)}
    </span>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-[#242424]">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-[#5C7C89]">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function LoadingState({ label = 'Loading records...' }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-16 text-sm text-slate-500">
      <Loader2 className="h-4 w-4 animate-spin text-navy-700" />
      <span>{label}</span>
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon?: React.ReactNode;
  title: string;
  description?: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-14 text-center">
      {icon && <div className="mb-3 text-slate-400">{icon}</div>}
      <p className="text-sm font-medium text-slate-800">{title}</p>
      {description && <p className="mt-1 max-w-md text-xs text-slate-500">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Modal({
  open,
  onClose,
  title,
  subtitle,
  children,
  maxWidth = 'max-w-xl',
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  children: React.ReactNode;
  maxWidth?: string;
}) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4">
      <div className={`w-full ${maxWidth} max-h-[90vh] flex flex-col rounded-2xl border border-[#E3EAED] bg-white shadow-xl`}>
        <div className="flex items-start justify-between border-b border-borderline px-5 py-3.5">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
            {subtitle && <p className="mt-0.5 text-xs text-slate-500">{subtitle}</p>}
          </div>
          <button
            onClick={onClose}
            className="rounded p-1 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700"
            aria-label="Close modal"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="overflow-y-auto px-5 py-4">{children}</div>
      </div>
    </div>
  );
}

export function StatStrip({
  items,
}: {
  items: Array<{ label: string; value: number | string; tone?: 'default' | 'navy' | 'amber' | 'red' | 'emerald' }>;
}) {
  const toneDot: Record<string, string> = {
    default: 'bg-[#5C7C89]',
    navy: 'bg-[#1F4959]',
    amber: 'bg-amber-500',
    red: 'bg-red-600',
    emerald: 'bg-[#1F4959]',
  };
  const toneText: Record<string, string> = {
    default: 'text-[#242424]',
    navy: 'text-[#001625]',
    amber: 'text-amber-700',
    red: 'text-red-700',
    emerald: 'text-[#1F4959]',
  };
  return (
    <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
      {items.map((item) => (
        <div key={item.label} className="stat-card">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-[#5C7C89]">{item.label}</span>
            <span className={`h-2 w-2 rounded-full ${toneDot[item.tone || 'default']}`} />
          </div>
          <div className={`mt-3 text-3xl font-semibold tracking-tight tabular-nums ${toneText[item.tone || 'default']}`}>
            {item.value}
          </div>
        </div>
      ))}
    </div>
  );
}

export function SkeletonRows({ rows = 4, className = '' }: { rows?: number; className?: string }) {
  return (
    <div className={`animate-pulse space-y-3 p-4 ${className}`}>
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="flex items-center justify-between gap-4">
          <div className="h-3.5 flex-1 rounded bg-slate-200/80" />
          <div className="h-3.5 w-20 rounded bg-slate-100" />
        </div>
      ))}
    </div>
  );
}

export function Pagination({
  page,
  pageSize,
  total,
  onPageChange,
}: {
  page: number;
  pageSize: number;
  total: number;
  onPageChange: (nextPage: number) => void;
}) {
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  if (total <= pageSize && page === 1) return null;
  const start = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const end = Math.min(total, page * pageSize);

  return (
    <div className="flex items-center justify-between border-t border-borderline bg-slate-50/60 px-4 py-2.5 text-xs text-slate-600">
      <span className="tabular-nums">
        Showing <strong>{start}–{end}</strong> of <strong>{total}</strong>
      </span>
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
          className="inline-flex items-center gap-0.5 rounded border border-borderline bg-white px-2 py-1 font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <ChevronLeft className="h-3.5 w-3.5" /> Prev
        </button>
        <span className="px-2 tabular-nums text-slate-500">
          {page} / {totalPages}
        </span>
        <button
          type="button"
          disabled={page >= totalPages}
          onClick={() => onPageChange(page + 1)}
          className="inline-flex items-center gap-0.5 rounded border border-borderline bg-white px-2 py-1 font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
        >
          Next <ChevronRight className="h-3.5 w-3.5" />
        </button>
      </div>
    </div>
  );
}

export function Drawer({
  open,
  onClose,
  title,
  subtitle,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  children: React.ReactNode;
}) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/35">
      <div className="absolute inset-0" onClick={onClose} />
      <aside className="relative z-10 flex h-full w-full max-w-xl flex-col border-l border-[#E3EAED] bg-white shadow-xl lg:rounded-l-[24px] overflow-hidden">
        <div className="flex items-start justify-between border-b border-borderline px-5 py-4">
          <div className="min-w-0 pr-3">
            <h2 className="text-sm font-semibold text-slate-900 leading-snug">{title}</h2>
            {subtitle && <p className="mt-0.5 text-xs text-slate-500">{subtitle}</p>}
          </div>
          <button
            onClick={onClose}
            className="rounded p-1 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700"
            aria-label="Close detail panel"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto px-5 py-4">{children}</div>
      </aside>
    </div>
  );
}
