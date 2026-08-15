import { getClaims } from "@/lib/api";
import { LoginForm } from "@/components/LoginForm";

export const dynamic = "force-dynamic";

export default async function LoginPage() {
  const claims = await getClaims();

  return (
    <main className="mx-auto flex min-h-dvh w-full max-w-md flex-col justify-center gap-8 px-6 py-12">
      <header className="space-y-2">
        <h1 className="text-2xl font-semibold tracking-tight text-ink">SkinSense AI</h1>
        <p className="text-sm text-ink-muted">
          Cosmetic skin-appearance analysis. Staff sign-in.
        </p>
      </header>

      <LoginForm />

      {/* The non-diagnostic notice is present before sign-in, not only on reports. */}
      <p className="rounded-card border border-notice-line bg-notice p-4 text-xs leading-relaxed text-notice-ink">
        {claims.disclaimers.primary}
      </p>
    </main>
  );
}
