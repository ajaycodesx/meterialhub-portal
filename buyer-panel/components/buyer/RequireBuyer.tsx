'use client';

import Link from 'next/link';
import { FaUser } from 'react-icons/fa6';
import { useAppContext } from '../../context/AppContext';
import { Button } from '../ui/Button';

export function RequireBuyer({ children, description = 'Sign in or create an account to see your orders and saved sites.' }: { children: React.ReactNode; description?: string }) {
  const { user, authLoading, authError, retryAuth, setIsAuthModalOpen } = useAppContext();
  if (authLoading) {
    return <p role="status" className="mx-auto max-w-3xl p-8 text-sm text-slate-600">Checking your account…</p>;
  }
  if (authError) {
    return (
      <div className="mx-auto grid w-full max-w-lg gap-4 px-4 py-12 text-center">
        <div role="alert" className="grid justify-items-center gap-4 rounded-3xl border border-slate-200 bg-white p-8 shadow-sm">
          <h1 className="text-xl font-medium text-slate-900">Unable to check your account</h1>
          <p className="text-sm text-slate-600">{authError}</p>
          <Button variant="primary" onClick={retryAuth}>Try again</Button>
          <Link href="/catalog" className="text-sm font-medium text-slate-700 underline">Browse materials</Link>
        </div>
      </div>
    );
  }
  if (!user.isLoggedIn) {
    return (
      <div className="mx-auto grid w-full max-w-lg gap-4 px-4 py-12 text-center">
        <div className="grid justify-items-center gap-4 rounded-3xl border border-slate-200 bg-white p-8 shadow-sm">
          <span className="grid h-12 w-12 place-items-center rounded-2xl bg-orange-50 text-[#FF6500]"><FaUser /></span>
          <h1 className="text-xl font-medium text-slate-900">Sign in to your account</h1>
          <p className="text-sm text-slate-600">{description}</p>
          <Button variant="primary" onClick={() => setIsAuthModalOpen(true)}>Sign in or create account</Button>
          <Link href="/catalog" className="text-sm font-medium text-slate-700 underline">Browse materials</Link>
        </div>
      </div>
    );
  }
  return <>{children}</>;
}
