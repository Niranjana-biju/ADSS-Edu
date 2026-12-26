import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  BrainCircuit,
  Building2,
  CheckCircle2,
  ClipboardCheck,
  FileText,
  GraduationCap,
  Lock,
  Mail,
  User as UserIcon,
} from 'lucide-react';
import { api } from '../api/client';
import { useAuth } from '../context/AuthContext';
import type { DemoAccount } from '../types';

export function LoginPage() {
  const { login, user } = useAuth();
  const navigate = useNavigate();

  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [demoAccounts, setDemoAccounts] = useState<DemoAccount[]>([]);

  // Faculty Sign Up fields (no role selector — backend enforces Faculty role)
  const [fullName, setFullName] = useState('');
  const [regEmail, setRegEmail] = useState('');
  const [regPassword, setRegPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [collegeName, setCollegeName] = useState('');
  const [department, setDepartment] = useState('');

  useEffect(() => {
    if (user) navigate('/dashboard', { replace: true });
  }, [user, navigate]);

  useEffect(() => {
    api.demoAccounts().then(setDemoAccounts).catch(() => setDemoAccounts([]));
  }, []);

  const switchMode = (next: 'login' | 'register') => {
    setMode(next);
    setError(null);
    if (next === 'register') setSuccess(null);
  };

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    setSubmitting(true);
    try {
      await login(email.trim(), password);
      navigate('/dashboard', { replace: true });
    } catch (err: any) {
      setError(err.message || 'Authentication failed. Please check your credentials.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);

    if (regPassword.length < 8 || !/[A-Za-z]/.test(regPassword) || !/\d/.test(regPassword)) {
      setError('Password must be at least 8 characters and include both letters and numbers.');
      return;
    }
    if (regPassword !== confirmPassword) {
      setError('Password and confirm password do not match.');
      return;
    }

    setSubmitting(true);
    try {
      const created = await api.registerFaculty({
        full_name: fullName.trim(),
        email: regEmail.trim(),
        password: regPassword,
        confirm_password: confirmPassword,
        college_name: collegeName.trim(),
        department: department.trim(),
      });
      setEmail(created.email);
      setPassword('');
      setFullName('');
      setRegEmail('');
      setRegPassword('');
      setConfirmPassword('');
      setCollegeName('');
      setDepartment('');
      setMode('login');
      setSuccess(`Faculty account created for ${created.email}. Please sign in to continue.`);
    } catch (err: any) {
      setError(err.message || 'Registration failed. Please check your details and try again.');
    } finally {
      setSubmitting(false);
    }
  };

  const fillDemo = (acc: DemoAccount) => {
    setEmail(acc.email);
    setPassword(acc.password);
    setError(null);
    setSuccess(null);
  };

  return (
    <div className="flex min-h-screen bg-[#001625]">
      {/* Left deep navy branding panel */}
      <div className="relative hidden lg:flex lg:w-[44%] flex-col justify-between overflow-hidden bg-[#001625] px-10 py-10 xl:px-14 xl:py-12">
        {/* Subtle teal ambient glow & faint geometric grid */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 opacity-45"
          style={{
            backgroundImage:
              'radial-gradient(circle at 18% 22%, rgba(31, 73, 89, 0.55) 0%, transparent 52%), radial-gradient(circle at 82% 85%, rgba(31, 73, 89, 0.35) 0%, transparent 50%)',
          }}
        />
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 opacity-[0.06]"
          style={{
            backgroundImage:
              'linear-gradient(to right, #9DC0CE 1px, transparent 1px), linear-gradient(to bottom, #9DC0CE 1px, transparent 1px)',
            backgroundSize: '40px 40px',
          }}
        />

        {/* Upper-left logo & branding */}
        <div className="relative z-10 flex items-center gap-3.5">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-white/15 bg-[#1F4959]/80 shadow-sm">
            <svg
              viewBox="0 0 28 28"
              fill="none"
              xmlns="http://www.w3.org/2000/svg"
              className="h-6 w-6"
              aria-hidden="true"
            >
              <path
                d="M14 2.5L5 6.2V13.4C5 19.1 8.8 24.1 14 25.6C19.2 24.1 23 19.1 23 13.4V6.2L14 2.5Z"
                stroke="#FFFFFF"
                strokeWidth="1.75"
                strokeLinejoin="round"
                fill="rgba(255,255,255,0.06)"
              />
              <rect
                x="10.2"
                y="8.4"
                width="7.6"
                height="10.2"
                rx="1.2"
                stroke="#B8D4DF"
                strokeWidth="1.4"
              />
              <path
                d="M12 13.7L13.5 15.2L16.3 11.9"
                stroke="#FFFFFF"
                strokeWidth="1.65"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </div>
          <div>
            <div className="text-base font-bold tracking-[0.12em] text-white leading-tight">
              ADSS PORTAL
            </div>
            <div className="mt-0.5 text-[10px] font-medium tracking-[0.18em] text-[#7FA0AE]">
              UNIVERSITY ADMINISTRATION
            </div>
          </div>
        </div>

        {/* Main heading, purpose statement & subtle decorative workflow */}
        <div className="relative z-10 my-auto max-w-md py-10">
          <h1 className="text-4xl xl:text-[42px] font-bold leading-[1.14] tracking-tight">
            <span className="block text-white">Better decisions.</span>
            <span className="block text-[#6EA4B8]">Stronger institutions.</span>
          </h1>

          <p className="mt-5 text-[15px] leading-relaxed text-[#B6CAD3]">
            Transforming meeting discussions into structured decisions, accountable actions and
            transparent academic governance.
          </p>

          {/* Subtle non-interactive decorative workflow illustration */}
          <div
            aria-hidden="true"
            className="mt-10 flex items-center gap-2 xl:gap-3"
          >
            <div className="flex flex-col items-start gap-2">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-white/15 bg-white/[0.05] text-[#D7E6EC]">
                <FileText className="h-[18px] w-[18px]" strokeWidth={1.7} />
              </div>
              <span className="text-[11px] font-medium leading-tight text-[#8FB0BE]">
                Meeting
                <br />
                Documents
              </span>
            </div>

            <div className="mb-7 flex flex-1 items-center gap-1 min-w-[20px] max-w-[44px]">
              <span className="h-px flex-1 bg-gradient-to-r from-[#5C7C89]/30 to-[#6EA4B8]/70" />
              <ArrowRight className="h-3 w-3 shrink-0 text-[#6EA4B8]/80" strokeWidth={2} />
            </div>

            <div className="flex flex-col items-start gap-2">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-[#6EA4B8]/35 bg-[#1F4959]/45 text-white">
                <BrainCircuit className="h-[18px] w-[18px]" strokeWidth={1.7} />
              </div>
              <span className="text-[11px] font-medium leading-tight text-[#B6CAD3]">
                AI
                <br />
                Intelligence
              </span>
            </div>

            <div className="mb-7 flex flex-1 items-center gap-1 min-w-[20px] max-w-[44px]">
              <span className="h-px flex-1 bg-gradient-to-r from-[#6EA4B8]/70 to-[#5C7C89]/40" />
              <ArrowRight className="h-3 w-3 shrink-0 text-[#6EA4B8]/80" strokeWidth={2} />
            </div>

            <div className="flex flex-col items-start gap-2">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-white/15 bg-white/[0.05] text-[#D7E6EC]">
                <ClipboardCheck className="h-[18px] w-[18px]" strokeWidth={1.7} />
              </div>
              <span className="text-[11px] font-medium leading-tight text-[#8FB0BE]">
                Decisions &amp;
                <br />
                Actions
              </span>
            </div>
          </div>
        </div>

        {/* Bottom spacer line for balanced vertical rhythm */}
        <div className="relative z-10 h-px w-16 bg-gradient-to-r from-[#6EA4B8]/50 to-transparent" aria-hidden="true" />
      </div>

      {/* Right curved white authentication section */}
      <div className="flex flex-1 items-center justify-center bg-white px-6 py-10 lg:rounded-l-[32px]">
        <div className="w-full max-w-md">
          <div className="mb-7 text-center lg:hidden">
            <h1 className="text-2xl font-bold tracking-[0.14em] text-[#001625]">
              ADSS PORTAL
            </h1>
          </div>

          <div className="rounded-2xl border border-[#E3EAED] bg-white p-7 shadow-sm">
            {mode === 'login' ? (
              <>
                <h2 className="text-lg font-semibold text-[#242424]">Sign in to your account</h2>
                <p className="mt-1 text-sm text-[#5C7C89]">
                  Use your university Faculty or Head of Department credentials.
                </p>

                {success && (
                  <div className="mt-4 flex items-start gap-2 rounded-xl border border-[#BBD4DC] bg-[#EEF4F6] px-3 py-2.5 text-xs text-[#1F4959]">
                    <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    <span>{success}</span>
                  </div>
                )}

                {error && (
                  <div className="mt-4 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2.5 text-xs text-red-800">
                    <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    <span>{error}</span>
                  </div>
                )}

                <form onSubmit={handleLogin} className="mt-5 space-y-4">
                  <div>
                    <label className="label-text" htmlFor="email">
                      Email address
                    </label>
                    <div className="relative">
                      <Mail className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#7C95A0]" />
                      <input
                        id="email"
                        type="email"
                        required
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        placeholder="name@university.edu"
                        className="input-field pl-9"
                        autoComplete="email"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="label-text" htmlFor="password">
                      Password
                    </label>
                    <div className="relative">
                      <Lock className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#7C95A0]" />
                      <input
                        id="password"
                        type="password"
                        required
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        placeholder="Enter your password"
                        className="input-field pl-9"
                        autoComplete="current-password"
                      />
                    </div>
                  </div>

                  <button type="submit" disabled={submitting} className="btn-primary w-full py-2.5">
                    {submitting ? 'Signing in...' : 'Sign In'}
                    <ArrowRight className="h-4 w-4" />
                  </button>
                </form>

                <div className="mt-5 border-t border-[#E3EAED] pt-4 text-center">
                  <button
                    type="button"
                    onClick={() => switchMode('register')}
                    className="text-sm font-medium text-[#1F4959] transition hover:text-[#001625] hover:underline"
                  >
                    New Faculty? Create an account
                  </button>
                </div>
              </>
            ) : (
              <>
                <h2 className="text-lg font-semibold text-[#242424]">Create Faculty Account</h2>
                <p className="mt-1 text-xs text-[#5C7C89]">
                  Public registration creates a Faculty account only.
                </p>

                {error && (
                  <div className="mt-4 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2.5 text-xs text-red-800">
                    <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    <span>{error}</span>
                  </div>
                )}

                <form onSubmit={handleRegister} className="mt-5 space-y-3.5">
                  <div>
                    <label className="label-text" htmlFor="reg-name">
                      Full Name
                    </label>
                    <div className="relative">
                      <UserIcon className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#7C95A0]" />
                      <input
                        id="reg-name"
                        type="text"
                        required
                        minLength={2}
                        maxLength={150}
                        value={fullName}
                        onChange={(e) => setFullName(e.target.value)}
                        placeholder="Dr. / Prof. Full Name"
                        className="input-field pl-9"
                        autoComplete="name"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="label-text" htmlFor="reg-email">
                      University Email Address
                    </label>
                    <div className="relative">
                      <Mail className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#7C95A0]" />
                      <input
                        id="reg-email"
                        type="email"
                        required
                        value={regEmail}
                        onChange={(e) => setRegEmail(e.target.value)}
                        placeholder="name@university.edu"
                        className="input-field pl-9"
                        autoComplete="email"
                      />
                    </div>
                  </div>

                  <div className="grid gap-3.5 sm:grid-cols-2">
                    <div>
                      <label className="label-text" htmlFor="reg-password">
                        Password
                      </label>
                      <div className="relative">
                        <Lock className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#7C95A0]" />
                        <input
                          id="reg-password"
                          type="password"
                          required
                          minLength={8}
                          value={regPassword}
                          onChange={(e) => setRegPassword(e.target.value)}
                          placeholder="Min 8 chars"
                          className="input-field pl-9"
                          autoComplete="new-password"
                        />
                      </div>
                    </div>

                    <div>
                      <label className="label-text" htmlFor="reg-confirm">
                        Confirm Password
                      </label>
                      <div className="relative">
                        <Lock className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#7C95A0]" />
                        <input
                          id="reg-confirm"
                          type="password"
                          required
                          minLength={8}
                          value={confirmPassword}
                          onChange={(e) => setConfirmPassword(e.target.value)}
                          placeholder="Repeat password"
                          className="input-field pl-9"
                          autoComplete="new-password"
                        />
                      </div>
                    </div>
                  </div>

                  <div>
                    <label className="label-text" htmlFor="reg-college">
                      College / Institution Name
                    </label>
                    <div className="relative">
                      <Building2 className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#7C95A0]" />
                      <input
                        id="reg-college"
                        type="text"
                        required
                        minLength={2}
                        maxLength={200}
                        value={collegeName}
                        onChange={(e) => setCollegeName(e.target.value)}
                        placeholder="Enter your college or institution"
                        className="input-field pl-9"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="label-text" htmlFor="reg-department">
                      Department
                    </label>
                    <div className="relative">
                      <GraduationCap className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#7C95A0]" />
                      <input
                        id="reg-department"
                        type="text"
                        required
                        minLength={2}
                        maxLength={150}
                        value={department}
                        onChange={(e) => setDepartment(e.target.value)}
                        placeholder="e.g. Computer Science and Engineering"
                        className="input-field pl-9"
                      />
                    </div>
                  </div>

                  <button type="submit" disabled={submitting} className="btn-primary w-full py-2.5">
                    {submitting ? 'Creating account...' : 'Create Faculty Account'}
                    <ArrowRight className="h-4 w-4" />
                  </button>
                </form>

                <div className="mt-5 border-t border-[#E3EAED] pt-4 text-center">
                  <button
                    type="button"
                    onClick={() => switchMode('login')}
                    className="inline-flex items-center gap-1.5 text-sm font-medium text-[#1F4959] transition hover:text-[#001625] hover:underline"
                  >
                    <ArrowLeft className="h-3.5 w-3.5" />
                    Back to Sign In
                  </button>
                </div>
              </>
            )}
          </div>

          {mode === 'login' && demoAccounts.length > 0 && (
            <div className="mt-5 rounded-2xl border border-[#E3EAED] bg-[#F7F9FA] p-4">
              <div className="mb-2.5 flex items-center justify-between">
                <span className="text-[11px] font-semibold uppercase tracking-wide text-[#5C7C89]">
                  Local Demo Accounts
                </span>
                <span className="text-[11px] text-[#7C95A0]">Click to autofill</span>
              </div>
              <div className="divide-y divide-[#E3EAED]">
                {demoAccounts.map((acc) => (
                  <button
                    key={acc.email}
                    type="button"
                    onClick={() => fillDemo(acc)}
                    className="flex w-full items-center justify-between rounded-xl px-2 py-2 text-left transition hover:bg-white"
                  >
                    <div className="min-w-0">
                      <div className="text-xs font-medium text-[#242424]">{acc.full_name}</div>
                      <div className="truncate text-[11px] text-[#5C7C89]">{acc.email}</div>
                    </div>
                    <span
                      className={`ml-2 shrink-0 rounded-full border px-2.5 py-0.5 text-[10px] font-semibold uppercase ${
                        acc.role === 'hod'
                          ? 'border-[#001625]/20 bg-[#001625] text-white'
                          : 'border-[#C9DAE0] bg-[#EEF4F6] text-[#1F4959]'
                      }`}
                    >
                      {acc.role}
                    </span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
