import Link from "next/link";
import { redirect } from "next/navigation";

import { ApiError, apiGet, getClaims } from "@/lib/api";
import { SignOutButton } from "@/components/SignOutButton";
import type { Staff } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function ClinicLayout({ children }: { children: React.ReactNode }) {
  let staff: Staff;
  try {
    staff = await apiGet<Staff>("/auth/me");
  } catch (error) {
    if (error instanceof ApiError && error.isUnauthorized) redirect("/login");
    throw error;
  }

  const claims = await getClaims();

  return (
    <div className="min-h-dvh">
      <header className="sticky top-0 z-10 border-b border-line bg-surface/95 backdrop-blur">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
          <Link href="/patients" className="font-semibold tracking-tight text-ink">
            SkinSense AI
          </Link>

          {/*
            The non-diagnostic badge is part of the app shell, not per-report. It is
            visible on every screen a patient might glance at over the clinician's
            shoulder.
          */}
          <span className="rounded-full border border-notice-line bg-notice px-2.5 py-1 text-xs font-medium text-notice-ink">
            {claims.disclaimers.badge}
          </span>

          <div className="ml-auto flex items-center gap-3 text-sm">
            <span className="hidden text-ink-muted sm:inline">{staff.full_name}</span>
            <SignOutButton />
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-5xl px-4 py-6">{children}</main>

      <footer className="mx-auto max-w-5xl px-4 pb-10 pt-4">
        <p className="text-xs leading-relaxed text-ink-subtle">{claims.disclaimers.report_footer}</p>
      </footer>
    </div>
  );
}
