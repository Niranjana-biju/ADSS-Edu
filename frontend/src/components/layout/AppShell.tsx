import React, { useEffect, useState } from 'react';
import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  BarChart3,
  BookOpenCheck,
  CheckSquare,
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  FileText,
  GitBranch,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquareText,
  ScrollText,
  ShieldCheck,
  StickyNote,
  X,
} from 'lucide-react';
import { api } from '../../api/client';
import { useAuth } from '../../context/AuthContext';
import type { OllamaStatus } from '../../types';

interface NavItem {
  to: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  hodOnly?: boolean;
  facultyOnly?: boolean;
}

const NAV_SECTIONS: Array<{ heading: string; items: NavItem[] }> = [
  {
    heading: 'Workspace',
    items: [
      { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard },
      { to: '/moms', label: 'MOM Documents', icon: FileText },
      { to: '/threads', label: 'Threads', icon: GitBranch },
      { to: '/notes', label: 'My Notes', icon: StickyNote, facultyOnly: true },
    ],
  },
  {
    heading: 'Governance',
    items: [
      { to: '/issues', label: 'Issues', icon: AlertTriangle },
      { to: '/proposals', label: 'Proposals', icon: ScrollText },
      { to: '/hod-review', label: 'HOD Review', icon: ClipboardCheck, hodOnly: true },
      { to: '/action-items', label: 'Action Items', icon: CheckSquare },
      { to: '/policies', label: 'Policies & History', icon: BookOpenCheck },
    ],
  },
  {
    heading: 'Intelligence',
    items: [
      { to: '/assistant', label: 'AI Assistant', icon: MessageSquareText },
      { to: '/analytics', label: 'Analytics', icon: BarChart3 },
    ],
  },
];

export function AppShell() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [ollama, setOllama] = useState<OllamaStatus | null>(null);

  useEffect(() => {
    api.assistantStatus().then(setOllama).catch(() => setOllama(null));
  }, []);

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  const SidebarContent = ({ isMobile = false }: { isMobile?: boolean }) => (
    <div className="flex h-full flex-col bg-[#001625] text-[#D7E3E8]">
      <div className="flex h-16 items-center justify-between border-b border-white/[0.08] px-4">
        <div className="flex items-center gap-2.5 overflow-hidden">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-[#1F4959] text-white">
            <ShieldCheck className="h-4 w-4" strokeWidth={2.2} />
          </div>
          {(!collapsed || isMobile) && (
            <div className="min-w-0 leading-tight">
              <div className="truncate text-sm font-semibold tracking-tight text-white">ADSS Portal</div>
              <div className="truncate text-[11px] text-[#7FA0AE]">Dept. Administration</div>
            </div>
          )}
        </div>
        {isMobile ? (
          <button onClick={() => setMobileOpen(false)} className="rounded-lg p-1 text-[#7FA0AE] hover:text-white">
            <X className="h-4 w-4" />
          </button>
        ) : (
          <button
            onClick={() => setCollapsed((c) => !c)}
            className="hidden rounded-lg p-1 text-[#7FA0AE] transition hover:bg-white/[0.08] hover:text-white lg:inline-flex"
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
        )}
      </div>

      <nav className="flex-1 overflow-y-auto px-3 py-5 space-y-6">
        {NAV_SECTIONS.map((section) => {
          const visibleItems = section.items.filter(
            (item) =>
              (!item.hodOnly || user?.role === 'hod') &&
              (!item.facultyOnly || user?.role === 'faculty')
          );
          if (visibleItems.length === 0) return null;
          return (
            <div key={section.heading}>
              {(!collapsed || isMobile) && (
                <div className="mb-2 px-3 text-[10px] font-semibold uppercase tracking-widest text-[#5C7C89]">
                  {section.heading}
                </div>
              )}
              <div className="space-y-1">
                {visibleItems.map((item) => {
                  const Icon = item.icon;
                  return (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      onClick={() => isMobile && setMobileOpen(false)}
                      title={collapsed && !isMobile ? item.label : undefined}
                      className={({ isActive }) =>
                        `group relative flex items-center gap-3 rounded-xl px-3 py-2 text-[13px] font-medium transition ${
                          isActive
                            ? 'bg-[#1F4959] text-white shadow-sm'
                            : 'text-[#B5CBD3] hover:bg-white/[0.06] hover:text-white'
                        } ${collapsed && !isMobile ? 'justify-center px-2' : ''}`
                      }
                    >
                      {({ isActive }) => (
                        <>
                          <Icon
                            className={`h-4 w-4 shrink-0 ${
                              isActive ? 'text-white' : 'text-[#7FA0AE] group-hover:text-white'
                            }`}
                          />
                          {(!collapsed || isMobile) && <span className="truncate">{item.label}</span>}
                        </>
                      )}
                    </NavLink>
                  );
                })}
              </div>
            </div>
          );
        })}
      </nav>

      <div className="border-t border-white/[0.08] p-3">
        {(!collapsed || isMobile) && user && (
          <div className="mb-2.5 rounded-xl bg-white/[0.06] px-3 py-2.5">
            <div className="truncate text-xs font-medium text-white">{user.full_name}</div>
            <div className="mt-0.5 truncate text-[11px] text-[#7FA0AE]">
              {user.role === 'hod' ? 'Head of Department' : 'Faculty Member'}
            </div>
          </div>
        )}
        <button
          onClick={handleLogout}
          className={`flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-xs font-medium text-[#B5CBD3] transition hover:bg-white/[0.08] hover:text-white ${
            collapsed && !isMobile ? 'justify-center px-2' : ''
          }`}
          title="Sign out"
        >
          <LogOut className="h-4 w-4 shrink-0" />
          {(!collapsed || isMobile) && <span>Sign out</span>}
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex h-screen overflow-hidden bg-[#001625]">
      {/* Desktop Deep Navy Sidebar */}
      <aside
        className={`hidden shrink-0 transition-all duration-200 lg:block ${
          collapsed ? 'w-[72px]' : 'w-[244px]'
        }`}
      >
        <SidebarContent />
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div className="fixed inset-0 bg-[#001625]/60 backdrop-blur-[1px]" onClick={() => setMobileOpen(false)} />
          <aside className="relative z-50 w-64 max-w-[82vw]">
            <SidebarContent isMobile />
          </aside>
        </div>
      )}

      {/* Curved White Main Workspace Panel */}
      <div className="flex min-w-0 flex-1 flex-col lg:py-2.5 lg:pr-2.5">
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden bg-white lg:rounded-[26px] lg:shadow-sm">
          <header className="flex h-16 shrink-0 items-center justify-between border-b border-[#E3EAED] bg-white px-5 lg:px-8">
            <div className="flex items-center gap-3 min-w-0">
              <button
                onClick={() => setMobileOpen(true)}
                className="rounded-xl p-1.5 text-[#5C7C89] hover:bg-[#F4F6F8] lg:hidden"
                aria-label="Open menu"
              >
                <Menu className="h-5 w-5" />
              </button>
              <div className="truncate text-xs font-medium text-[#5C7C89]">
                {user?.department_name || 'Department of Computer Science & Engineering'}
              </div>
            </div>

            <div className="flex items-center gap-3">
              {ollama && (
                <NavLink
                  to="/assistant"
                  className="hidden items-center gap-2 rounded-full border border-[#E3EAED] bg-[#F4F6F8] px-3 py-1 text-[11px] font-medium text-[#242424] transition hover:bg-[#E8EEF1] sm:inline-flex"
                  title={ollama.message}
                >
                  <span
                    className={`h-2 w-2 rounded-full ${
                      ollama.available && ollama.model_installed ? 'bg-[#1F4959]' : 'bg-amber-500'
                    }`}
                  />
                  {ollama.available && ollama.model_installed
                    ? ollama.configured_model
                    : 'Ollama offline'}
                </NavLink>
              )}
              <span className="rounded-full bg-[#1F4959] px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-white">
                {user?.role === 'hod' ? 'HOD' : 'Faculty'}
              </span>
            </div>
          </header>

          <main className="flex-1 overflow-y-auto bg-white px-5 py-7 lg:px-9">
            <div className="mx-auto max-w-[1360px]">
              <Outlet />
            </div>
          </main>
        </div>
      </div>
    </div>
  );
}
