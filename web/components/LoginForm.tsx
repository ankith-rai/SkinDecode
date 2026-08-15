"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { readErrorDetail } from "@/lib/errors";

export function LoginForm() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [isPending, startTransition] = useTransition();

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);

    const form = new FormData(event.currentTarget);
    const response = await fetch("/api/proxy/auth/login", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        email: String(form.get("email") ?? ""),
        password: String(form.get("password") ?? ""),
      }),
    });

    if (!response.ok) {
      setError(await readErrorDetail(response, "Sign-in failed. Please try again."));
      return;
    }

    // The API set httpOnly cookies on this origin via the proxy; refresh so the
    // server components re-render as signed in.
    startTransition(() => {
      router.replace("/patients");
      router.refresh();
    });
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <div className="space-y-1.5">
        <label htmlFor="email" className="block text-sm font-medium text-ink">
          Email
        </label>
        <input
          id="email"
          name="email"
          type="email"
          required
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          className="touch-target w-full rounded-lg border border-line bg-surface px-3 py-2 text-base text-ink outline-none focus:border-accent"
        />
      </div>

      <div className="space-y-1.5">
        <label htmlFor="password" className="block text-sm font-medium text-ink">
          Password
        </label>
        <input
          id="password"
          name="password"
          type="password"
          required
          autoComplete="current-password"
          className="touch-target w-full rounded-lg border border-line bg-surface px-3 py-2 text-base text-ink outline-none focus:border-accent"
        />
      </div>

      {error ? (
        <p role="alert" className="text-sm text-score-low">
          {error}
        </p>
      ) : null}

      <button
        type="submit"
        disabled={isPending}
        className="touch-target w-full rounded-lg bg-accent px-4 py-2.5 text-base font-medium text-white transition-colors hover:bg-accent-hover disabled:opacity-60"
      >
        {isPending ? "Signing in…" : "Sign in"}
      </button>
    </form>
  );
}
