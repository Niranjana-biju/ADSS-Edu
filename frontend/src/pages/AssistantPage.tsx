import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowUp,
  Check,
  FileText,
  History,
  Loader2,
  MessageSquare,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Square,
  Trash2,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import { formatDate } from '../components/ui/Primitives';
import { useToast } from '../context/ToastContext';
import type {
  AssistantConversationSummary,
  AssistantMessageRecord,
  AssistantSource,
  OllamaStatus,
} from '../types';

const SUGGESTED_QUESTIONS = [
  'How many open issues are there?',
  'Which proposals are awaiting approval?',
  'Show overdue action items',
  'What was decided about the 1-1-1 LTP structure?',
  'Who is responsible for the LMS rollout?',
];

const ACTIVE_CONV_STORAGE_KEY = 'adss_active_assistant_conv_id';

interface ChatTurn {
  id: number | string;
  role: 'user' | 'assistant';
  content: string;
  sources: AssistantSource[];
  retrieval_mode?: string | null;
  model_used?: string | null;
  cached?: boolean;
  elapsed_ms?: number | null;
  warning?: string | null;
  created_at?: string;
  streaming?: boolean;
}

function modeLabel(turn: ChatTurn): string {
  if (turn.cached) return 'Cached';
  if (turn.retrieval_mode === 'direct_db') return 'Instant DB Query';
  if (turn.retrieval_mode === 'vector_json') return `RAG · ${turn.model_used || 'Ollama'}`;
  return turn.model_used ? `Lexical · ${turn.model_used}` : 'Direct Match';
}

function dateGroupLabel(iso: string): 'Today' | 'Yesterday' | 'Previous 7 Days' | 'Older' {
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return 'Older';
  const now = new Date();
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const startOfDay = new Date(dt.getFullYear(), dt.getMonth(), dt.getDate()).getTime();
  const diffDays = Math.floor((startOfToday - startOfDay) / 86400000);
  if (diffDays <= 0) return 'Today';
  if (diffDays === 1) return 'Yesterday';
  if (diffDays < 7) return 'Previous 7 Days';
  return 'Older';
}

function formatTime(iso?: string): string {
  if (!iso) return '';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return '';
  return dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function renderInlineMarkdown(text: string): React.ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-[#242424]">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
      return (
        <em key={idx} className="italic text-[#455F6B]">
          {part.slice(1, -1)}
        </em>
      );
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code key={idx} className="rounded bg-[#E7EEF1] px-1 py-0.5 font-mono text-[12px] text-[#001625]">
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

function FormattedAnswer({ text }: { text: string }) {
  const lines = text.split(/\r?\n/);
  return (
    <div className="space-y-1.5 text-sm leading-relaxed text-[#242424]">
      {lines.map((raw, idx) => {
        const line = raw.trimEnd();
        if (!line.trim()) return <div key={idx} className="h-1" />;

        // Markdown heading or standalone bold section title
        const headingMatch = line.match(/^#{1,4}\s+(.+)$/);
        const sectionMatch = line.match(
          /^\*\*((?:\d+\.\s*)?(?:From ADSS Records|Existing Related Tasks|Direct Curriculum Tasks|Supporting Tasks|Suggested Proposals|Recommendation|Suggested Implementation|AI-Generated Proposal Ideas[^*]*|New Suggested Proposal Ideas|Suggested New Proposal Ideas|Practical Implementation Recommendations|Existing Curriculum-Related Tasks|Existing Proposals and Decisions|Directly Related[^*]*|A\.\s*Direct Curriculum Changes|B\.\s*Supporting Initiatives|C\.\s*Related Administrative Initiatives|Supporting Initiatives|Related Administrative Initiatives|Related Records|Key Differences[^*]*|Existing Approved Proposals[^*]*))\*\*:?$/i
        );
        if (headingMatch || sectionMatch) {
          const title = headingMatch ? headingMatch[1] : sectionMatch![1];
          const isSuggested = /suggested|ai-generated|proposal ideas|practical implementation|recommendation/i.test(title);
          const isSupporting = /supporting|related administrative|related records/i.test(title);
          return (
            <div
              key={idx}
              className={`mt-2.5 first:mt-0 inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide ${
                isSuggested
                  ? 'bg-[#EEF4F6] text-[#1F4959] border border-[#C9DAE0]'
                  : isSupporting
                  ? 'bg-[#E7EEF1] text-[#355360] border border-[#D4E0E5]'
                  : 'bg-[#001625] text-white'
              }`}
            >
              {title}
            </div>
          );
        }

        const subBullet = line.match(/^\s{2,}[-*]\s+(.+)$/);
        if (subBullet) {
          return (
            <div key={idx} className="flex gap-2 pl-6 text-[13px] text-[#333333]">
              <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-[#5C7C89]" />
              <span>{renderInlineMarkdown(subBullet[1])}</span>
            </div>
          );
        }

        const bullet = line.match(/^[-*]\s+(.+)$/);
        if (bullet) {
          return (
            <div key={idx} className="flex gap-2 pl-1">
              <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-[#1F4959]" />
              <span>{renderInlineMarkdown(bullet[1])}</span>
            </div>
          );
        }

        const numbered = line.match(/^(\d+\.)\s+(.+)$/);
        if (numbered) {
          return (
            <div key={idx} className="flex gap-2 pl-1">
              <span className="shrink-0 font-semibold text-[#1F4959] tabular-nums">{numbered[1]}</span>
              <span>{renderInlineMarkdown(numbered[2])}</span>
            </div>
          );
        }

        return <p key={idx}>{renderInlineMarkdown(line)}</p>;
      })}
    </div>
  );
}

function mapRecordToTurn(msg: AssistantMessageRecord): ChatTurn {
  return {
    id: msg.id,
    role: msg.role,
    content: msg.content,
    sources: msg.source_references || [],
    retrieval_mode: msg.retrieval_mode,
    model_used: msg.model_used,
    cached: msg.cached,
    elapsed_ms: msg.elapsed_ms,
    warning: msg.warning,
    created_at: msg.created_at,
    streaming: false,
  };
}

export function AssistantPage() {
  const toast = useToast();
  const [status, setStatus] = useState<OllamaStatus | null>(null);
  const [conversations, setConversations] = useState<AssistantConversationSummary[]>([]);
  const [convSearch, setConvSearch] = useState('');
  const [activeConvId, setActiveConvId] = useState<number | null>(null);
  const [activeTitle, setActiveTitle] = useState<string>('');
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [loadingConv, setLoadingConv] = useState(false);
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(false);
  const [reindexing, setReindexing] = useState(false);
  const [renamingId, setRenamingId] = useState<number | null>(null);
  const [renameDraft, setRenameDraft] = useState('');
  const [historyOpen, setHistoryOpen] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  const loadStatus = (force = false) => {
    api.assistantStatus(force).then(setStatus).catch(() => setStatus(null));
  };

  const loadConversations = useCallback(async (searchText?: string) => {
    try {
      const list = await api.listConversations(searchText);
      setConversations(list);
      return list;
    } catch {
      return [];
    }
  }, []);

  const openConversation = useCallback(
    async (convId: number, persistKey = true) => {
      if (abortRef.current) {
        abortRef.current.abort();
        abortRef.current = null;
        setLoading(false);
      }
      setLoadingConv(true);
      try {
        const detail = await api.getConversation(convId);
        setActiveConvId(detail.id);
        setActiveTitle(detail.title);
        setTurns(detail.messages.map(mapRecordToTurn));
        setHistoryOpen(false);
        if (persistKey) sessionStorage.setItem(ACTIVE_CONV_STORAGE_KEY, String(detail.id));
      } catch (err: any) {
        sessionStorage.removeItem(ACTIVE_CONV_STORAGE_KEY);
        if (err?.status === 403 || err?.status === 404) {
          toast.push('Conversation not available.', 'error');
        }
      } finally {
        setLoadingConv(false);
      }
    },
    [toast]
  );

  // Initial load: Ollama status + user's persisted conversations + restore last active chat
  useEffect(() => {
    loadStatus();
    let mounted = true;
    loadConversations().then((list) => {
      if (!mounted) return;
      const savedId = Number(sessionStorage.getItem(ACTIVE_CONV_STORAGE_KEY) || '0');
      if (savedId && list.some((c) => c.id === savedId)) {
        openConversation(savedId, false);
      }
    });
    return () => {
      mounted = false;
      abortRef.current?.abort();
    };
  }, [loadConversations, openConversation]);

  // Debounced conversation search
  useEffect(() => {
    const t = setTimeout(() => {
      loadConversations(convSearch);
    }, 220);
    return () => clearTimeout(t);
  }, [convSearch, loadConversations]);

  useEffect(() => {
    if (turns.length > 0) {
      endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
    }
  }, [turns.length]);

  const groupedConversations = useMemo(() => {
    const order: Array<'Today' | 'Yesterday' | 'Previous 7 Days' | 'Older'> = [
      'Today',
      'Yesterday',
      'Previous 7 Days',
      'Older',
    ];
    const map: Record<string, AssistantConversationSummary[]> = {
      Today: [],
      Yesterday: [],
      'Previous 7 Days': [],
      Older: [],
    };
    for (const c of conversations) {
      map[dateGroupLabel(c.updated_at)].push(c);
    }
    return order
      .map((label) => ({ label, items: map[label] }))
      .filter((g) => g.items.length > 0);
  }, [conversations]);

  const startNewChat = () => {
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
      setLoading(false);
    }
    setActiveConvId(null);
    setActiveTitle('');
    setTurns([]);
    setQuestion('');
    setHistoryOpen(false);
    sessionStorage.removeItem(ACTIVE_CONV_STORAGE_KEY);
  };

  const stopGeneration = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    setLoading(false);
    setTurns((prev) => prev.map((t) => (t.streaming ? { ...t, streaming: false } : t)));
  };

  const ask = async (qText: string) => {
    const q = qText.trim();
    if (!q || loading) return;
    setLoading(true);
    setQuestion('');

    const stamp = Date.now();
    const userTempId = `u-${stamp}`;
    const asstTempId = `a-${stamp}`;
    const nowIso = new Date().toISOString();

    setTurns((prev) => [
      ...prev,
      { id: userTempId, role: 'user', content: q, sources: [], created_at: nowIso },
      {
        id: asstTempId,
        role: 'assistant',
        content: '',
        sources: [],
        retrieval_mode: 'pending',
        created_at: nowIso,
        streaming: true,
      },
    ]);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await api.askAssistantStream(
        q,
        {
          onMeta: (meta) => {
            if (meta.conversation_id) {
              setActiveConvId(meta.conversation_id);
              sessionStorage.setItem(ACTIVE_CONV_STORAGE_KEY, String(meta.conversation_id));
            }
            if (meta.conversation_title) {
              setActiveTitle(meta.conversation_title);
            }
            setTurns((prev) =>
              prev.map((item) => {
                if (item.id === userTempId && meta.user_message_id) {
                  return { ...item, id: meta.user_message_id };
                }
                if (item.id === asstTempId) {
                  return {
                    ...item,
                    sources: meta.sources || [],
                    retrieval_mode: meta.retrieval_mode,
                    model_used: meta.model_used,
                    cached: meta.cached,
                  };
                }
                return item;
              })
            );
          },
          onToken: (text) => {
            setTurns((prev) =>
              prev.map((item) =>
                item.id === asstTempId ? { ...item, content: item.content + text } : item
              )
            );
          },
          onDone: (info) => {
            setTurns((prev) =>
              prev.map((item) =>
                item.id === asstTempId
                  ? {
                      ...item,
                      id: info.assistant_message_id ?? item.id,
                      streaming: false,
                      elapsed_ms: info.elapsed_ms,
                      cached: info.cached ?? item.cached,
                    }
                  : item
              )
            );
            loadConversations(convSearch);
          },
          onError: (warning) => {
            setTurns((prev) =>
              prev.map((item) =>
                item.id === asstTempId ? { ...item, streaming: false, warning } : item
              )
            );
            loadConversations(convSearch);
          },
        },
        controller.signal,
        undefined,
        activeConvId
      );
    } catch (err: any) {
      if (err?.name !== 'AbortError') {
        const msg = err.message || 'Query failed.';
        toast.push(msg, 'error');
        setTurns((prev) =>
          prev.map((item) =>
            item.id === asstTempId
              ? { ...item, streaming: false, warning: msg, content: item.content || `Error: ${msg}` }
              : item
          )
        );
      }
    } finally {
      abortRef.current = null;
      setLoading(false);
    }
  };

  const commitRename = async (id: number) => {
    const trimmed = renameDraft.trim();
    if (!trimmed) {
      setRenamingId(null);
      return;
    }
    try {
      const updated = await api.renameConversation(id, trimmed);
      setConversations((prev) => prev.map((c) => (c.id === id ? updated : c)));
      if (activeConvId === id) setActiveTitle(updated.title);
      toast.push('Conversation renamed.', 'success');
    } catch (err: any) {
      toast.push(err.message || 'Failed to rename conversation.', 'error');
    } finally {
      setRenamingId(null);
    }
  };

  const handleDelete = async (conv: AssistantConversationSummary) => {
    if (!window.confirm(`Delete conversation "${conv.title}"?`)) return;
    try {
      await api.deleteConversation(conv.id);
      setConversations((prev) => prev.filter((c) => c.id !== conv.id));
      if (activeConvId === conv.id) {
        startNewChat();
      }
      toast.push('Conversation deleted.', 'success');
    } catch (err: any) {
      toast.push(err.message || 'Failed to delete conversation.', 'error');
    }
  };

  const handleReindex = async () => {
    setReindexing(true);
    try {
      const res = await api.reindexAssistant();
      toast.push(
        `Indexed ${res.indexed_chunks} chunk(s)${res.vectors_generated ? ' with embeddings' : ' (lexical mode)'}.`,
        'success'
      );
      loadStatus(true);
    } catch (err: any) {
      toast.push(err.message, 'error');
    } finally {
      setReindexing(false);
    }
  };

  const renderInputBar = (centered = false) => (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        ask(question);
      }}
      className={`flex items-center gap-2 rounded-2xl border border-[#DCE5E9] bg-[#F7F9FA] px-4 py-2.5 shadow-sm transition focus-within:border-[#1F4959] focus-within:bg-white ${
        centered ? 'w-full max-w-2xl' : 'w-full'
      }`}
    >
      <input
        className="flex-1 bg-transparent text-sm text-[#242424] placeholder:text-[#7C95A0] focus:outline-none"
        value={question}
        onChange={(e) => setQuestion(e.target.value)}
        placeholder="Ask about open issues, proposals, overdue tasks, or meeting decisions..."
      />
      {loading ? (
        <button
          type="button"
          onClick={stopGeneration}
          className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#001625] text-white transition hover:bg-red-700"
          title="Stop generating"
        >
          <Square className="h-3.5 w-3.5 fill-current" />
        </button>
      ) : (
        <button
          type="submit"
          disabled={!question.trim()}
          className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#1F4959] text-white transition hover:bg-[#001625] disabled:cursor-not-allowed disabled:bg-[#DCE5E9] disabled:text-[#8FA3AC]"
          title="Send question"
        >
          <ArrowUp className="h-4 w-4" strokeWidth={2.5} />
        </button>
      )}
    </form>
  );

  const historySidebarContent = (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between gap-2 pb-3">
        <button
          type="button"
          onClick={startNewChat}
          className="flex flex-1 items-center justify-center gap-2 rounded-xl bg-[#001625] px-3 py-2 text-xs font-medium text-white transition hover:bg-[#1F4959]"
        >
          <Plus className="h-3.5 w-3.5" />
          New Chat
        </button>
        <button
          type="button"
          onClick={() => setHistoryOpen(false)}
          className="rounded-lg p-1.5 text-[#5C7C89] hover:bg-[#E7EEF1] lg:hidden"
          title="Close history"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="relative mb-3">
        <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-[#7C95A0]" />
        <input
          value={convSearch}
          onChange={(e) => setConvSearch(e.target.value)}
          placeholder="Search conversations..."
          className="w-full rounded-xl border border-[#DCE5E9] bg-white py-1.5 pl-8 pr-3 text-xs text-[#242424] placeholder:text-[#7C95A0] focus:border-[#1F4959] focus:outline-none"
        />
      </div>

      <div className="flex-1 space-y-4 overflow-y-auto pr-1">
        {groupedConversations.length === 0 ? (
          <div className="px-2 py-6 text-center text-xs text-[#7C95A0]">
            {convSearch.trim() ? 'No matching conversations.' : 'Your private chats appear here.'}
          </div>
        ) : (
          groupedConversations.map((group) => (
            <div key={group.label}>
              <div className="mb-1.5 px-2 text-[10px] font-semibold uppercase tracking-wider text-[#5C7C89]">
                {group.label}
              </div>
              <div className="space-y-0.5">
                {group.items.map((conv) => {
                  const isActive = conv.id === activeConvId;
                  const isRenaming = renamingId === conv.id;
                  return (
                    <div
                      key={conv.id}
                      className={`group flex items-center gap-1.5 rounded-xl px-2.5 py-2 text-xs transition ${
                        isActive
                          ? 'bg-[#1F4959] text-white'
                          : 'text-[#242424] hover:bg-[#E7EEF1]'
                      }`}
                    >
                      {isRenaming ? (
                        <form
                          className="flex flex-1 items-center gap-1"
                          onSubmit={(e) => {
                            e.preventDefault();
                            commitRename(conv.id);
                          }}
                        >
                          <input
                            autoFocus
                            value={renameDraft}
                            onChange={(e) => setRenameDraft(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === 'Escape') setRenamingId(null);
                            }}
                            className="w-full rounded-md bg-white px-1.5 py-0.5 text-xs text-[#242424] focus:outline-none"
                          />
                          <button type="submit" className="p-0.5 hover:opacity-80" title="Save">
                            <Check className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => setRenamingId(null)}
                            className="p-0.5 hover:opacity-80"
                            title="Cancel"
                          >
                            <X className="h-3.5 w-3.5" />
                          </button>
                        </form>
                      ) : (
                        <>
                          <button
                            type="button"
                            onClick={() => openConversation(conv.id)}
                            className="flex min-w-0 flex-1 items-center gap-2 text-left"
                            title={conv.title}
                          >
                            <MessageSquare
                              className={`h-3.5 w-3.5 shrink-0 ${
                                isActive ? 'text-[#CBE0E7]' : 'text-[#5C7C89]'
                              }`}
                            />
                            <span className="truncate font-medium">{conv.title}</span>
                          </button>
                          <div
                            className={`flex shrink-0 items-center gap-0.5 ${
                              isActive ? 'opacity-100' : 'opacity-0 group-hover:opacity-100'
                            } transition`}
                          >
                            <button
                              type="button"
                              onClick={() => {
                                setRenamingId(conv.id);
                                setRenameDraft(conv.title);
                              }}
                              className={`rounded p-1 ${
                                isActive ? 'hover:bg-white/15 text-white' : 'hover:bg-white text-[#5C7C89]'
                              }`}
                              title="Rename"
                            >
                              <Pencil className="h-3 w-3" />
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDelete(conv)}
                              className={`rounded p-1 ${
                                isActive ? 'hover:bg-red-500/30 text-white' : 'hover:bg-red-50 text-red-600'
                              }`}
                              title="Delete"
                            >
                              <Trash2 className="h-3 w-3" />
                            </button>
                          </div>
                        </>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          ))
        )}
      </div>

      <div className="mt-2 border-t border-[#E3EAED] pt-2 text-[10px] text-[#7C95A0]">
        Chats are private to your account.
      </div>
    </div>
  );

  return (
    <div className="relative flex h-[calc(100vh-7.5rem)] min-h-[540px] gap-4">
      {/* Desktop Persistent Chat History Sidebar */}
      <aside className="hidden w-64 shrink-0 rounded-2xl border border-[#E3EAED] bg-[#F4F6F8] p-3 lg:block">
        {historySidebarContent}
      </aside>

      {/* Mobile/Tablet Slide-Over History Drawer */}
      {historyOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-[#001625]/40" onClick={() => setHistoryOpen(false)} />
          <aside className="relative z-10 w-72 max-w-[85vw] bg-[#F4F6F8] p-3 shadow-xl">
            {historySidebarContent}
          </aside>
        </div>
      )}

      {/* Main Conversational Workspace */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top Bar */}
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-2">
            <button
              type="button"
              onClick={() => setHistoryOpen(true)}
              className="btn-secondary py-1.5 px-2.5 text-xs lg:hidden"
              title="Chat History"
            >
              <History className="h-3.5 w-3.5" />
              History
            </button>
            {activeTitle && (
              <h2 className="truncate text-sm font-semibold text-[#242424]" title={activeTitle}>
                {activeTitle}
              </h2>
            )}
            {status && (
              <span className="hidden sm:inline-flex items-center gap-1.5 rounded-full border border-[#E3EAED] bg-[#F4F6F8] px-3 py-1 text-[11px] font-medium text-[#242424]">
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    status.available && status.model_installed ? 'bg-[#1F4959]' : 'bg-amber-500'
                  }`}
                />
                {status.available && status.model_installed
                  ? `${status.configured_model} · ${status.embedded_chunks ?? 0}/${status.indexed_chunks} embedded`
                  : status.message}
              </span>
            )}
            {status && !(status.available && status.model_installed) && (
              <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />
            )}
          </div>
          <button
            onClick={handleReindex}
            disabled={reindexing}
            className="btn-secondary py-1.5 px-3 text-xs"
          >
            {reindexing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
            Reindex RAG
          </button>
        </div>

        {/* Messages / Welcome Area */}
        {loadingConv ? (
          <div className="flex flex-1 items-center justify-center text-sm text-[#5C7C89]">
            <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading conversation...
          </div>
        ) : turns.length === 0 ? (
          <div className="flex flex-1 flex-col items-center justify-center px-4 pb-8 text-center">
            <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-[#001625] text-white shadow-sm">
              <Sparkles className="h-5 w-5" />
            </div>
            <h1 className="text-2xl font-semibold tracking-tight text-[#242424]">
              ADSS Decision Assistant
            </h1>
            <p className="mt-2 max-w-lg text-sm text-[#5C7C89]">
              Ask factual status questions for instant database answers, or explore verified Minutes of
              Meetings and policies with grounded local RAG retrieval.
            </p>

            <div className="mt-7 flex w-full justify-center">
              {renderInputBar(true)}
            </div>

            <div className="mt-5 flex max-w-2xl flex-wrap items-center justify-center gap-2">
              {SUGGESTED_QUESTIONS.map((q) => (
                <button
                  key={q}
                  type="button"
                  onClick={() => ask(q)}
                  className="rounded-full border border-[#DCE5E9] bg-white px-3.5 py-1.5 text-xs font-medium text-[#1F4959] transition hover:border-[#1F4959] hover:bg-[#EEF4F6]"
                >
                  {q}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <>
            <div className="flex-1 space-y-5 overflow-y-auto px-1 py-3">
              <div className="mx-auto max-w-3xl space-y-5">
                {turns.map((turn) =>
                  turn.role === 'user' ? (
                    <div key={turn.id} className="flex justify-end">
                      <div className="max-w-[82%] rounded-2xl rounded-tr-sm bg-[#001625] px-4 py-2.5 text-sm text-white">
                        <div>{turn.content}</div>
                        {turn.created_at && (
                          <div className="mt-1 text-right text-[10px] text-white/60">
                            {formatTime(turn.created_at)}
                          </div>
                        )}
                      </div>
                    </div>
                  ) : (
                    <div key={turn.id} className="rounded-2xl border border-[#E3EAED] bg-[#F4F6F8] p-5">
                      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#5C7C89]">
                        <span className="inline-flex items-center gap-1.5 font-semibold text-[#1F4959]">
                          <span className="h-2 w-2 rounded-full bg-[#1F4959]" />
                          ADSS Assistant
                        </span>
                        <div className="flex items-center gap-2 tabular-nums">
                          {turn.streaming ? (
                            <span className="inline-flex items-center gap-1.5 font-medium text-[#1F4959]">
                              <Loader2 className="h-3 w-3 animate-spin" /> Generating...
                            </span>
                          ) : (
                            <>
                              <span className="rounded-full border border-[#DCE5E9] bg-white px-2.5 py-0.5 font-medium text-[#1F4959]">
                                {modeLabel(turn)}
                              </span>
                              {turn.elapsed_ms !== null && turn.elapsed_ms !== undefined && (
                                <span>
                                  {turn.elapsed_ms < 1000
                                    ? `${turn.elapsed_ms} ms`
                                    : `${(turn.elapsed_ms / 1000).toFixed(1)} s`}
                                </span>
                              )}
                              {turn.created_at && <span>{formatTime(turn.created_at)}</span>}
                            </>
                          )}
                        </div>
                      </div>

                      <div className="text-sm leading-relaxed text-[#242424]">
                        {turn.content ? (
                          <FormattedAnswer text={turn.content} />
                        ) : turn.streaming ? (
                          'Retrieving verified records...'
                        ) : (
                          ''
                        )}
                        {turn.streaming && (
                          <span className="ml-0.5 inline-block h-3.5 w-1.5 animate-pulse bg-[#1F4959] align-middle" />
                        )}
                      </div>

                      {turn.sources.length > 0 && (
                        <div className="mt-4 border-t border-[#DCDCDC] pt-3">
                          <div className="mb-2 text-[10px] font-semibold uppercase tracking-wider text-[#777777]">
                            Verified Sources ({turn.sources.length})
                          </div>
                          <div className="grid gap-2 sm:grid-cols-2">
                            {turn.sources.map((s, sIdx) => (
                              <div
                                key={`${s.source_type}-${s.source_id}-${sIdx}`}
                                className="rounded-lg border border-[#E5E5E5] bg-white px-3 py-2 text-xs"
                              >
                                <div className="flex items-center justify-between gap-2">
                                  <span className="inline-flex items-center gap-1 truncate font-medium text-[#242424]">
                                    <FileText className="h-3 w-3 shrink-0 text-[#777777]" />
                                    {s.source_title}
                                  </span>
                                  <span className="shrink-0 font-mono text-[10px] text-[#777777]">
                                    {s.source_type}
                                  </span>
                                </div>
                                {s.meeting_title && (
                                  <div className="mt-0.5 truncate text-[11px] text-[#777777]">
                                    {s.meeting_title}
                                    {s.meeting_date ? ` (${formatDate(s.meeting_date)})` : ''}
                                  </div>
                                )}
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {!turn.streaming && turn.sources.length === 0 && (
                        <div className="mt-3 text-xs text-[#777777]">
                          No matching verified records found.{' '}
                          <Link to="/moms" className="font-medium text-[#1F4959] underline">
                            View MOM documents
                          </Link>{' '}
                          to expand the knowledge base.
                        </div>
                      )}
                    </div>
                  )
                )}
                <div ref={endRef} />
              </div>
            </div>

            <div className="mx-auto w-full max-w-3xl pt-3">
              {renderInputBar(false)}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
