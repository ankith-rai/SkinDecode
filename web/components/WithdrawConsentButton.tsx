"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

export function WithdrawConsentButton({ patientId }: { patientId: string }) {
  const router = useRouter();
  const [isConfirming, setConfirming] = useState(false);
  const [isBusy, setBusy] = useState(false);

  async function withdraw() {
    setBusy(true);
    await fetch(`/api/proxy/patients/${patientId}/consent`, { method: "DELETE" }).catch(
      () => undefined,
    );
    setBusy(false);
    setConfirming(false);
    router.refresh();
  }

  if (!isConfirming) {
    return (
      <button
        type="button"
        onClick={() => setConfirming(true)}
        className="rounded-lg border border-line px-2.5 py-1 text-xs text-ink transition-colors hover:border-line-strong"
      >
        Withdraw
      </button>
    );
  }

  return (
    <div className="space-y-2">
      {/*
        Stating what withdrawal does *not* do matters: a clinician who assumes it
        deletes the photos would be giving the patient wrong information.
      */}
      <p className="text-xs leading-relaxed text-notice-ink">
        This stops any further analysis for this patient. It does not delete
        photographs already held — deletion is a separate, admin-only action.
      </p>
      <div className="flex gap-2">
        <button
          type="button"
          onClick={withdraw}
          disabled={isBusy}
          className="rounded-lg bg-accent px-2.5 py-1 text-xs font-medium text-white disabled:opacity-60"
        >
          {isBusy ? "Withdrawing…" : "Confirm withdrawal"}
        </button>
        <button
          type="button"
          onClick={() => setConfirming(false)}
          className="rounded-lg border border-line px-2.5 py-1 text-xs text-ink"
        >
          Cancel
        </button>
      </div>
    </div>
  );
}
