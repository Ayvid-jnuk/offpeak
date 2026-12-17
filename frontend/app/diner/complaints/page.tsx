"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import type {
  CaseDetail, CaseNotification, CaseSummary, ComplaintCategory, Restaurant, RiskCaseStatus,
} from "@/lib/types";
import { Badge, Button, Card, EmptyState, ErrorBanner, Input, Textarea } from "@/components/ui";

const CATEGORIES: ComplaintCategory[] = [
  "BYPASS", "UNHONOURED_OFFER", "PAYMENT", "REWARD", "BOOKING", "OTHER",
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

export default function DinerComplaintsPage() {
  const router = useRouter();
  const [restaurants, setRestaurants] = useState<Restaurant[]>([]);
  const [cases, setCases] = useState<CaseSummary[] | null>(null);
  const [notifications, setNotifications] = useState<CaseNotification[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [restaurantId, setRestaurantId] = useState("");
  const [category, setCategory] = useState<ComplaintCategory>("UNHONOURED_OFFER");
  const [description, setDescription] = useState("");
  const [bookingId, setBookingId] = useState("");
  const [claimId, setClaimId] = useState("");
  const [evType, setEvType] = useState("RECEIPT");
  const [evTitle, setEvTitle] = useState("");
  const [evContent, setEvContent] = useState("");
  const [evRef, setEvRef] = useState("");

  const load = useCallback(() => {
    api.get<CaseSummary[]>("/cases").then(setCases).catch(() => setCases([]));
    api.get<CaseNotification[]>("/cases/notifications").then(setNotifications).catch(() => setNotifications([]));
  }, []);

  useEffect(() => {
    load();
    api.get<Restaurant[]>("/restaurants").then(setRestaurants).catch(() => setRestaurants([]));
  }, [load]);

  async function submitComplaint() {
    setError(null);
    setBusy(true);
    try {
      const evidence = evContent.trim()
        ? [{
            evidence_type: evType,
            title: evTitle.trim() || undefined,
            content_text: evContent.trim(),
            reference_ref: evRef.trim() || undefined,
          }]
        : [];
      const created = await api.post<CaseDetail>("/complaints", {
        restaurant_id: restaurantId,
        category,
        description: description.trim(),
        booking_id: bookingId.trim() || undefined,
        claim_id: claimId.trim() || undefined,
        evidence,
      });
      router.push(`/diner/complaints/${created.id}`);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't submit complaint");
    } finally {
      setBusy(false);
    }
  }

  async function markRead(id: string) {
    try {
      const updated = await api.post<CaseNotification>(`/cases/notifications/${id}/read`);
      setNotifications((prev) => prev?.map((n) => (n.id === id ? updated : n)) ?? prev);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't mark notification read");
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="font-display text-3xl">Support</h1>
        <p className="text-sm text-ink/60 mt-1">
          Report an issue with an offer, payment, booking or reward. Complaints become tracked cases with evidence and appeal rights.
        </p>
      </div>

      {error && <ErrorBanner message={error} />}

      {notifications && notifications.length > 0 && (
        <section>
          <h2 className="font-display text-xl mb-2">Notifications</h2>
          <p className="text-xs text-ink/50 mb-3">In-app notification history. No external messages are sent.</p>
          <div className="flex flex-col gap-2">
            {notifications.map((n) => (
              <Card key={n.id} className="text-sm flex flex-col gap-1">
                <div className="flex items-start justify-between gap-2">
                  <p className="font-medium">{n.title}</p>
                  {!n.read_at && <Badge tone="saffron">NEW</Badge>}
                </div>
                <p className="text-xs text-ink/60">{n.body}</p>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs text-ink/40">{new Date(n.created_at).toLocaleString()}</span>
                  <div className="flex items-center gap-2">
                    <Link href={`/diner/complaints/${n.case_id}`} className="text-xs text-teal underline">
                      View case
                    </Link>
                    {!n.read_at && (
                      <button
                        onClick={() => markRead(n.id)}
                        className="text-xs text-teal underline"
                      >
                        Mark read
                      </button>
                    )}
                  </div>
                </div>
              </Card>
            ))}
          </div>
        </section>
      )}

      <section>
        <h2 className="font-display text-xl mb-2">My complaints & cases</h2>
        {cases && cases.length === 0 && (
          <EmptyState title="No cases yet" body="If something goes wrong with an off-peak offer or visit, file a complaint and track it here." />
        )}
        <div className="flex flex-col gap-2">
          {cases?.map((c) => (
            <Link key={c.id} href={`/diner/complaints/${c.id}`}>
              <Card className="text-sm">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="font-mono text-xs">{c.case_ref}</span>
                  <Badge tone={STATUS_TONE[c.status]}>{c.status}</Badge>
                  {c.complaint && <Badge tone="neutral">{c.complaint.category}</Badge>}
                </div>
                <p className="mt-1 line-clamp-2">{c.summary}</p>
                <p className="text-xs text-ink/50 mt-1">
                  {c.restaurant_name ?? "Restaurant"} · {new Date(c.created_at).toLocaleDateString()}
                </p>
              </Card>
            </Link>
          ))}
        </div>
      </section>

      <Card className="flex flex-col gap-3">
        <p className="font-display text-xl">File a complaint</p>
        <label className="flex flex-col gap-1 text-sm">
          <span className="text-ink/70">Restaurant</span>
          <select
            value={restaurantId}
            onChange={(e) => setRestaurantId(e.target.value)}
            className="px-4 py-2.5 rounded-xl border border-line bg-paper"
          >
            <option value="">Select a restaurant…</option>
            {restaurants.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm">
          <span className="text-ink/70">Category</span>
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value as ComplaintCategory)}
            className="px-4 py-2.5 rounded-xl border border-line bg-paper"
          >
            {CATEGORIES.map((c) => <option key={c} value={c}>{c.replace("_", " ")}</option>)}
          </select>
        </label>
        <Textarea
          label="What happened?"
          rows={4}
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          placeholder="Describe the issue with dates, amounts and what you expected."
        />
        <div className="grid grid-cols-2 gap-2">
          <Input label="Booking ID (optional)" value={bookingId} onChange={(e) => setBookingId(e.target.value)} />
          <Input label="Claim ID (optional)" value={claimId} onChange={(e) => setClaimId(e.target.value)} />
        </div>
        <div className="border-t border-line pt-3 flex flex-col gap-2">
          <p className="text-sm font-medium">Attach optional evidence</p>
          <div className="grid grid-cols-2 gap-2">
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-ink/70">Type</span>
              <select
                value={evType}
                onChange={(e) => setEvType(e.target.value)}
                className="px-4 py-2.5 rounded-xl border border-line bg-paper"
              >
                {["RECEIPT", "SCREENSHOT", "LINK", "NOTE"].map((k) => <option key={k} value={k}>{k}</option>)}
              </select>
            </label>
            <Input label="Title" value={evTitle} onChange={(e) => setEvTitle(e.target.value)} />
          </div>
          <Textarea
            label="Evidence details"
            rows={2}
            value={evContent}
            onChange={(e) => setEvContent(e.target.value)}
            placeholder="Describe the receipt/screenshot or paste a description."
          />
          <Input
            label="Reference link (optional, http/https)"
            value={evRef}
            onChange={(e) => setEvRef(e.target.value)}
          />
        </div>
        <Button
          disabled={busy || !restaurantId || !description.trim()}
          onClick={submitComplaint}
        >
          {busy ? "Submitting…" : "Submit complaint"}
        </Button>
      </Card>
    </div>
  );
}
