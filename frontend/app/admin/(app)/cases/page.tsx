"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import type { CaseDetail, CaseSummary, RiskCaseStatus } from "@/lib/types";
import { Badge, Button, Card, EmptyState, ErrorBanner, Input, Textarea } from "@/components/ui";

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

export default function AdminCasesPage() {
  const router = useRouter();
  const [cases, setCases] = useState<CaseSummary[] | null>(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [priorityFilter, setPriorityFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [summary, setSummary] = useState("");
  const [restaurantId, setRestaurantId] = useState("");
  const [subjectDinerId, setSubjectDinerId] = useState("");
  const [signalId, setSignalId] = useState("");
  const [priority, setPriority] = useState("NORMAL");

  const load = useCallback(() => {
    const params = new URLSearchParams();
    if (statusFilter) params.set("status", statusFilter);
    if (priorityFilter) params.set("priority", priorityFilter);
    if (typeFilter) params.set("case_type", typeFilter);
    const query = params.toString();
    api.get<CaseSummary[]>(`/admin/cases${query ? `?${query}` : ""}`)
      .then(setCases)
      .catch((e) => {
        setCases([]);
        setError(e instanceof ApiError ? e.message : "Couldn't load cases");
      });
  }, [statusFilter, priorityFilter, typeFilter]);

  useEffect(() => {
    load();
  }, [load]);

  async function createInvestigation() {
    setError(null);
    setBusy(true);
    try {
      const created = await api.post<CaseDetail>("/admin/cases", {
        summary: summary.trim(),
        restaurant_id: restaurantId.trim() || undefined,
        subject_diner_id: subjectDinerId.trim() || undefined,
        signal_id: signalId.trim() || undefined,
        priority,
      });
      router.push(`/admin/cases/${created.id}`);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't create investigation case");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="font-display text-3xl">Cases & complaints</h1>
        <p className="text-sm text-ink/60 mt-1">
          Every complaint and fraud investigation with its evidence chain, decision, holds and appeal history.
        </p>
      </div>

      {error && <ErrorBanner message={error} />}

      <Card className="flex flex-col gap-3">
        <p className="font-medium text-sm">Open fraud investigation</p>
        <Textarea
          label="Summary"
          rows={2}
          value={summary}
          onChange={(e) => setSummary(e.target.value)}
          placeholder="What is being investigated and why?"
        />
        <div className="grid md:grid-cols-3 gap-3">
          <Input label="Restaurant ID (optional)" value={restaurantId} onChange={(e) => setRestaurantId(e.target.value)} />
          <Input label="Subject diner ID (optional)" value={subjectDinerId} onChange={(e) => setSubjectDinerId(e.target.value)} />
          <Input label="Linked signal ID (optional)" value={signalId} onChange={(e) => setSignalId(e.target.value)} />
        </div>
        <div className="flex items-end gap-3">
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-ink/70">Priority</span>
            <select
              value={priority}
              onChange={(e) => setPriority(e.target.value)}
              className="px-4 py-2.5 rounded-xl border border-line bg-paper"
            >
              {["LOW", "NORMAL", "HIGH", "URGENT"].map((p) => <option key={p} value={p}>{p}</option>)}
            </select>
          </label>
          <Button disabled={busy || !summary.trim()} onClick={createInvestigation}>
            Open investigation
          </Button>
        </div>
      </Card>

      <div className="flex gap-3 flex-wrap items-end">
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
        <label className="flex flex-col gap-1 text-sm">
          <span className="text-ink/70">Priority</span>
          <select
            value={priorityFilter}
            onChange={(e) => setPriorityFilter(e.target.value)}
            className="px-4 py-2 rounded-xl border border-line bg-paper"
          >
            <option value="">All</option>
            {["LOW", "NORMAL", "HIGH", "URGENT"].map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm">
          <span className="text-ink/70">Type</span>
          <select
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            className="px-4 py-2 rounded-xl border border-line bg-paper"
          >
            <option value="">All</option>
            <option value="COMPLAINT">COMPLAINT</option>
            <option value="FRAUD_INVESTIGATION">FRAUD_INVESTIGATION</option>
          </select>
        </label>
      </div>

      {cases && cases.length === 0 && (
        <EmptyState title="No cases match" body="Diner complaints and admin investigations will appear here." />
      )}

      <div className="flex flex-col gap-2">
        {cases?.map((c) => (
          <Link key={c.id} href={`/admin/cases/${c.id}`}>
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
                    {c.restaurant_name ?? "No restaurant"} · {new Date(c.created_at).toLocaleString()}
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
