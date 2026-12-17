"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { MerchantVerification, RestaurantApplication } from "@/lib/types";
import { Badge, Button, Card, EmptyState, ErrorBanner } from "@/components/ui";

const STATUS_TONE: Record<RestaurantApplication["status"], "neutral" | "success" | "danger" | "saffron"> = {
  PENDING: "saffron",
  APPROVED: "success",
  REJECTED: "danger",
};

const GATE_TONE: Record<MerchantVerification["status"], "neutral" | "success" | "danger" | "saffron"> = {
  PENDING: "saffron",
  VERIFIED: "success",
  REJECTED: "danger",
};

const GATE_LABEL: Record<MerchantVerification["kind"], string> = {
  IDENTITY: "Identity",
  BRANCH: "Branch",
  SETTLEMENT: "Settlement",
};

export default function ApplicationsPage() {
  const [apps, setApps] = useState<RestaurantApplication[] | null>(null);
  const [gates, setGates] = useState<Record<string, MerchantVerification[]>>({});
  const [error, setError] = useState<string | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  const load = useCallback(() => {
    api.get<RestaurantApplication[]>("/admin/applications")
      .then((list) => {
        setApps(list);
        list.forEach((app) => {
          api.get<MerchantVerification[]>(`/admin/applications/${app.id}/verifications`)
            .then((g) => setGates((prev) => ({ ...prev, [app.id]: g })))
            .catch(() => null);
        });
      })
      .catch(() => setApps([]));
  }, []);

  useEffect(load, [load]);

  async function reviewGate(appId: string, kind: string, status: "VERIFIED" | "REJECTED") {
    setError(null);
    setBusyKey(`${appId}:${kind}`);
    try {
      await api.post(`/admin/applications/${appId}/verifications/${kind}`, {
        status,
        notes: status === "VERIFIED" ? "Verified by admin" : "Failed verification",
      });
      const updated = await api.get<MerchantVerification[]>(`/admin/applications/${appId}/verifications`);
      setGates((prev) => ({ ...prev, [appId]: updated }));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't update verification gate");
    } finally {
      setBusyKey(null);
    }
  }

  async function review(id: string, action: "approve" | "reject") {
    setError(null);
    setBusyKey(`${id}:${action}`);
    try {
      await api.post(`/admin/applications/${id}/${action}`, { notes: null });
      load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't update application");
    } finally {
      setBusyKey(null);
    }
  }

  return (
    <div>
      <h1 className="font-display text-3xl mb-2">Applications</h1>
      <p className="text-sm text-ink/60 mb-6">
        Verify identity, branch and settlement gates before approving a merchant location.
      </p>
      {error && <div className="mb-4"><ErrorBanner message={error} /></div>}

      {apps && apps.length === 0 && (
        <EmptyState title="No applications" body="Restaurant applications will appear here as they come in." />
      )}

      <div className="flex flex-col gap-4">
        {apps?.map((app) => {
          const appGates = gates[app.id] ?? [];
          const allVerified =
            appGates.length === 3 && appGates.every((g) => g.status === "VERIFIED");
          return (
            <Card key={app.id} className="flex flex-col gap-4">
              <div className="flex items-start justify-between gap-4">
                <div>
                  <div className="flex items-center gap-2 mb-1">
                    <p className="font-medium">{app.name}</p>
                    <Badge tone={STATUS_TONE[app.status]}>{app.status}</Badge>
                  </div>
                  <p className="text-sm text-ink/50">
                    {app.cuisine} · {app.address} · {app.seating_capacity} seats
                  </p>
                  <p className="text-xs text-ink/50 mt-1">
                    Legal owner: {app.legal_owner_name || "—"} · Reg: {app.registration_ref || "—"} ·{" "}
                    Branch: {app.branch_name || "—"} · TZ: {app.timezone || "Asia/Kathmandu"}
                  </p>
                  <p className="text-xs text-ink/50">
                    Settlement: {app.settlement_beneficiary || "—"} · Acct: {app.settlement_account_ref || "—"}
                  </p>
                </div>
                {app.status === "PENDING" && (
                  <div className="flex flex-col items-end gap-2">
                    <div className="flex gap-2">
                      <Button
                        variant="ghost"
                        disabled={busyKey !== null}
                        onClick={() => review(app.id, "reject")}
                      >
                        Reject
                      </Button>
                      <Button
                        disabled={busyKey !== null || !allVerified}
                        onClick={() => review(app.id, "approve")}
                      >
                        Approve
                      </Button>
                    </div>
                    {!allVerified && (
                      <span className="text-xs text-ink/50">
                        All three verification gates must be VERIFIED
                      </span>
                    )}
                  </div>
                )}
              </div>

              <div className="border-t border-line pt-3">
                <p className="text-xs font-medium text-ink/60 mb-2">Verification gates</p>
                <div className="flex flex-col gap-2">
                  {appGates.map((gate) => (
                    <div
                      key={gate.id}
                      className="flex items-center justify-between gap-3 rounded-xl border border-line px-3 py-2"
                    >
                      <div className="flex items-center gap-2 text-sm">
                        <span className="font-medium">{GATE_LABEL[gate.kind]}</span>
                        <Badge tone={GATE_TONE[gate.status]}>{gate.status}</Badge>
                        {gate.evidence_ref && (
                          <span className="text-xs text-ink/40">{gate.evidence_ref}</span>
                        )}
                      </div>
                      {app.status === "PENDING" && (
                        <div className="flex gap-2">
                          <Button
                            variant="ghost"
                            className="px-3 py-1 text-xs"
                            disabled={busyKey !== null}
                            onClick={() => reviewGate(app.id, gate.kind, "REJECTED")}
                          >
                            Reject gate
                          </Button>
                          <Button
                            className="px-3 py-1 text-xs"
                            disabled={busyKey !== null}
                            onClick={() => reviewGate(app.id, gate.kind, "VERIFIED")}
                          >
                            Verify
                          </Button>
                        </div>
                      )}
                    </div>
                  ))}
                  {appGates.length === 0 && (
                    <p className="text-xs text-ink/40">Loading verification gates…</p>
                  )}
                </div>
              </div>
            </Card>
          );
        })}
      </div>
    </div>
  );
}
