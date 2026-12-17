"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { api, ApiError } from "@/lib/api";
import type { CaseSummary, RiskCaseStatus } from "@/lib/types";
import { Badge, Card, EmptyState, ErrorBanner } from "@/components/ui";

const STATUSES: RiskCaseStatus[] = [
  "OPEN", "TRIAGE", "EVIDENCE_COLLECTION", "MERCHANT_RESPONSE", "DECISION",
  "ACTION", "NO_ACTION", "APPEAL", "FINAL_REVIEW", "CLOSED",
];

const STATUS_TONE: Record<RiskCaseStatus, "neutral" | "success" | "danger" | "saffron"> = {
  OPEN: "saffron",
  TRIAGE: "saffron",
  EVIDENCE_COLLECTION: "saffron",
  MERCHANT_RESPONSE: "saffron",
  DECISION: "saffron",
  ACTION: "success",
  NO_ACTION: "success",
  APPEAL: "danger",
  FINAL_REVIEW: "saffron",
  CLOSED: "neutral",
};

export default function RestaurantCasesPage() {
  const [cases, setCases] = useState<CaseSummary[] | null>(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    const query = statusFilter ? `?status=${encodeURIComponent(statusFilter)}` : "";
    api.get<CaseSummary[]>(`/cases${query}`)
      .then(setCases)
      .catch((e) => {
        setCases([]);
        setError(e instanceof ApiError ? e.message : "Couldn't load cases");
      });
  }, [statusFilter]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="font-display text-3xl">Cases & complaints</h1>
        <p className="text-sm text-ink/60 mt-1">
          Complaints and investigations linked to your restaurant. Respond with evidence and appeal decisions.
        </p>
      </div>

      {error && <ErrorBanner message={error} />}

      <div className="flex items-end gap-3">
        <label className="flex flex-col gap-1 text-sm">
          <span className="text-ink/70">Status</span>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-4 py-2 rounded-xl border border-line bg-paper"
          >
            <option value="">All</option>
            {STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </label>
      </div>

      {cases && cases.length === 0 && (
        <EmptyState title="No cases" body="When a diner files a complaint about your restaurant, it appears here for response." />
      )}

      <div className="flex flex-col gap-2">
        {cases?.map((c) => (
          <Link key={c.id} href={`/restaurant/cases/${c.id}`}>
            <Card className="text-sm hover:border-teal-soft transition-colors">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-mono text-xs">{c.case_ref}</span>
                    <Badge tone={STATUS_TONE[c.status]}>{c.status}</Badge>
                    <Badge tone="neutral">{c.case_type.replace("_", " ")}</Badge>
                    <Badge tone={c.priority === "HIGH" || c.priority === "URGENT" ? "danger" : "neutral"}>
                      {c.priority}
                    </Badge>
                  </div>
                  <p className="mt-1 truncate">{c.summary}</p>
                  <p className="text-xs text-ink/50 mt-1">
                    {new Date(c.created_at).toLocaleString()}
                    {c.complaint ? ` · ${c.complaint.category}` : ""}
                  </p>
                </div>
                {c.resolution_outcome && <Badge tone="neutral">{c.resolution_outcome}</Badge>}
              </div>
            </Card>
          </Link>
        ))}
      </div>
    </div>
  );
}
