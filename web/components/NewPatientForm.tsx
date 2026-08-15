"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { readErrorDetail } from "@/lib/errors";

export function NewPatientForm() {
  const router = useRouter();
  const [isOpen, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setSaving] = useState(false);

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSaving(true);

    const form = new FormData(event.currentTarget);
    const fitzpatrick = String(form.get("fitzpatrick_type") ?? "");

    const response = await fetch("/api/proxy/patients", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        display_name: String(form.get("display_name") ?? ""),
        clinic_reference: String(form.get("clinic_reference") ?? "") || null,
        fitzpatrick_type: fitzpatrick ? Number(fitzpatrick) : null,
      }),
    });

    setSaving(false);

    if (!response.ok) {
      setError(await readErrorDetail(response, "Could not create the profile."));
      return;
    }

    setOpen(false);
    router.refresh();
  }

  if (!isOpen) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="touch-target rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-accent-hover"
      >
        New patient
      </button>
    );
  }

  return (
    <form
      onSubmit={onSubmit}
      className="w-full space-y-4 rounded-card border border-line bg-surface p-4"
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-1.5">
          <label htmlFor="display_name" className="block text-sm font-medium text-ink">
            Name
          </label>
          <input
            id="display_name"
            name="display_name"
            required
            maxLength={200}
            className="touch-target w-full rounded-lg border border-line bg-surface px-3 py-2 text-base text-ink outline-none focus:border-accent"
          />
        </div>

        <div className="space-y-1.5">
          <label htmlFor="clinic_reference" className="block text-sm font-medium text-ink">
            Chart number <span className="text-ink-subtle">(optional)</span>
          </label>
          <input
            id="clinic_reference"
            name="clinic_reference"
            maxLength={64}
            className="touch-target w-full rounded-lg border border-line bg-surface px-3 py-2 text-base text-ink outline-none focus:border-accent"
          />
        </div>
      </div>

      <div className="space-y-1.5">
        <label htmlFor="fitzpatrick_type" className="block text-sm font-medium text-ink">
          Skin type <span className="text-ink-subtle">(optional)</span>
        </label>
        <select
          id="fitzpatrick_type"
          name="fitzpatrick_type"
          defaultValue=""
          className="touch-target w-full rounded-lg border border-line bg-surface px-3 py-2 text-base text-ink outline-none focus:border-accent"
        >
          <option value="">Estimate from the photo</option>
          <option value="1">I</option>
          <option value="2">II</option>
          <option value="3">III</option>
          <option value="4">IV</option>
          <option value="5">V</option>
          <option value="6">VI</option>
        </select>
        {/* Explaining why this is asked, rather than leaving it as an unexplained field. */}
        <p className="text-xs leading-relaxed text-ink-subtle">
          Fitzpatrick type sets tone-appropriate baselines for the colour measurements, and
          adjusts how much confidence they are given. Leave it blank to have it estimated
          from the photo instead.
        </p>
      </div>

      {error ? (
        <p role="alert" className="text-sm text-score-low">
          {error}
        </p>
      ) : null}

      <div className="flex gap-2">
        <button
          type="submit"
          disabled={isSaving}
          className="touch-target rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-accent-hover disabled:opacity-60"
        >
          {isSaving ? "Saving…" : "Create profile"}
        </button>
        <button
          type="button"
          onClick={() => setOpen(false)}
          className="touch-target rounded-lg border border-line px-4 py-2 text-sm text-ink"
        >
          Cancel
        </button>
      </div>
    </form>
  );
}
