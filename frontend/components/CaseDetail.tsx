"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { api, ApiError } from "@/lib/api";
import type {
  CaseDetail as CaseDetailType,
  RiskCaseStatus,
  RiskEvidenceKind,
  RiskHold,
  RiskHoldScope,
} from "@/lib/types";
import { Badge, Button, Card, EmptyState, ErrorBanner, Input, Textarea } from "@/components/ui";

type Mode = "ADMIN" | "MERCHANT" | "DINER";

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

const ADMIN_TRANSITION_TARGETS: Record<RiskCaseStatus, RiskCaseStatus[]> = {
  OPEN: ["TRIAGE"],
  TRIAGE: ["EVIDENCE_COLLECTION", "MERCHANT_RESPONSE", "DECISION"],
  EVIDENCE_COLLECTION: ["MERCHANT_RESPONSE", "DECISION"],
  MERCHANT_RESPONSE: ["EVIDENCE_COLLECTION", "DECISION"],
  DECISION: ["EVIDENCE_COLLECTION"],
  ACTION: [],
  NO_ACTION: [],
  APPEAL: [],
  FINAL_REVIEW: [],
  CLOSED: [],
};

const DECISION_OUTCOMES = [
  "UPHELD",
  "WARNING",
  "CUSTOMER_REMEDY",
  "REVERSIBLE_HOLD",
  "DISMISSED",
  "NO_ACTION",
];

const HOLD_SCOPES: RiskHoldScope[] = [
  "REWARD_EARNING",
  "REWARD_REDEMPTION",
  "PAYMENT_SETTLEMENT",
  "OFFER_PUBLISHING",
];

const DINER_EVIDENCE_KINDS: RiskEvidenceKind[] = [
  "NOTE",
  "RECEIPT",
  "SCREENSHOT",
  "LINK",
  "CUSTOMER_STATEMENT",
];

const MERCHANT_EVIDENCE_KINDS: RiskEvidenceKind[] = [
  "NOTE",
  "RECEIPT",
  "SCREENSHOT",
  "LINK",
  "MERCHANT_STATEMENT",
];

const ADMIN_EVIDENCE_KINDS: RiskEvidenceKind[] = [
  "NOTE",
  "RECEIPT",
  "SCREENSHOT",
  "LINK",
  "SYSTEM_RECORD",
  "MERCHANT_STATEMENT",
  "CUSTOMER_STATEMENT",
  "ADMIN_NOTE",
];

function fmt(value: string | null | undefined) {
  if (!value) return "—";
  return new Date(value).toLocaleString();
}

function shortHash(value: string | null) {
  if (!value) return "—";
  return `${value.slice(0, 12)}…`;
}

export function CaseDetail({
  caseId,
  mode,
  backHref,
  backLabel,
}: {
  caseId: string;
  mode: Mode;
  backHref: string;
  backLabel: string;
}) {
  const [detail, setDetail] = useState<CaseDetailType | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [verifyResult, setVerifyResult] = useState<string | null>(null);

  const [evidenceType, setEvidenceType] = useState<string>("NOTE");
  const [evidenceTitle, setEvidenceTitle] = useState("");
  const [evidenceContent, setEvidenceContent] = useState("");
  const [evidenceRef, setEvidenceRef] = useState("");
  const [evidenceVisibility, setEvidenceVisibility] = useState("ALL_PARTIES");

  const [responseMessage, setResponseMessage] = useState("");
  const [responseRef, setResponseRef] = useState("");
  const [appealReason, setAppealReason] = useState("");

  const [transitionStatus, setTransitionStatus] = useState("");
  const [transitionNotes, setTransitionNotes] = useState("");
  const [decisionOutcome, setDecisionOutcome] = useState("NO_ACTION");
  const [decisionNotes, setDecisionNotes] = useState("");
  const [closeNotes, setCloseNotes] = useState("");
  const [holdScope, setHoldScope] = useState<RiskHoldScope>("REWARD_EARNING");
  const [holdTargetType, setHoldTargetType] = useState<"DINER" | "RESTAURANT">("DINER");
  const [holdTargetId, setHoldTargetId] = useState("");
  const [holdReason, setHoldReason] = useState("");
  const [holdReleaseReasons, setHoldReleaseReasons] = useState<Record<string, string>>({});
  const [appealNotes, setAppealNotes] = useState<Record<string, string>>({});
  const [linkSignalId, setLinkSignalId] = useState("");

  const detailPath = mode === "ADMIN" ? `/admin/cases/${caseId}` : `/cases/${caseId}`;

  const load = useCallback(() => {
    api.get<CaseDetailType>(detailPath)
      .then(setDetail)
      .catch((e) => setError(e instanceof ApiError ? e.message : "Couldn't load this case"));
  }, [detailPath]);

  useEffect(() => {
    load();
  }, [load]);

  const evidenceKinds = useMemo(() => {
    if (mode === "ADMIN") return ADMIN_EVIDENCE_KINDS;
    if (mode === "MERCHANT") return MERCHANT_EVIDENCE_KINDS;
    return DINER_EVIDENCE_KINDS;
  }, [mode]);

  async function runAction(fn: () => Promise<CaseDetailType>, message: string) {
    setError(null);
    setNotice(null);
    setBusy(true);
    try {
      const updated = await fn();
      setDetail(updated);
      setNotice(message);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Action failed");
    } finally {
      setBusy(false);
    }
  }

  async function verifyChain() {
    setError(null);
    setNotice(null);
    try {
      const result = await api.get<{ valid: boolean; evidence_count: number; broken_at_evidence_id: string | null }>(
        `/admin/cases/${caseId}/evidence/verify`
      );
      setVerifyResult(
        result.valid
          ? `Chain valid across ${result.evidence_count} evidence item(s).`
          : `Chain invalid at evidence ${result.broken_at_evidence_id}`
      );
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't verify evidence chain");
    }
  }

  async function submitEvidence() {
    const payload: Record<string, unknown> = {
      evidence_type: evidenceType,
      title: evidenceTitle.trim() || undefined,
      content_text: evidenceContent.trim(),
      reference_ref: evidenceRef.trim() || undefined,
    };
    if (mode === "ADMIN" && evidenceVisibility !== "ALL_PARTIES") {
      payload.visibility = evidenceVisibility;
    }
    const path = mode === "ADMIN" ? `/admin/cases/${caseId}/evidence` : `/cases/${caseId}/evidence`;
    await runAction(() => api.post<CaseDetailType>(path, payload), "Evidence added.");
    setEvidenceTitle("");
    setEvidenceContent("");
    setEvidenceRef("");
  }

  async function submitMerchantResponse() {
    await runAction(
      () => api.post<CaseDetailType>(`/cases/${caseId}/respond`, {
        message: responseMessage.trim(),
        reference_ref: responseRef.trim() || undefined,
      }),
      "Merchant response submitted."
    );
    setResponseMessage("");
    setResponseRef("");
  }

  async function submitAppeal() {
    await runAction(
      () => api.post<CaseDetailType>(`/cases/${caseId}/appeal`, { reason: appealReason.trim() }),
      "Appeal filed for final review."
    );
    setAppealReason("");
  }

  async function submitTransition() {
    await runAction(
      () => api.post<CaseDetailType>(`/admin/cases/${caseId}/transition`, {
        status: transitionStatus,
        notes: transitionNotes.trim() || undefined,
      }),
      "Case transitioned."
    );
    setTransitionNotes("");
  }

  async function submitDecision() {
    await runAction(
      () => api.post<CaseDetailType>(`/admin/cases/${caseId}/decision`, {
        outcome: decisionOutcome,
        notes: decisionNotes.trim(),
      }),
      "Decision recorded."
    );
    setDecisionNotes("");
  }

  async function submitClose() {
    await runAction(
      () => api.post<CaseDetailType>(`/admin/cases/${caseId}/close`, {
        notes: closeNotes.trim() || undefined,
      }),
      "Case closed."
    );
    setCloseNotes("");
  }

  async function submitHold() {
    await runAction(
      () => api.post<CaseDetailType>(`/admin/cases/${caseId}/holds`, {
        scope: holdScope,
        target_type: holdTargetType,
        target_id: holdTargetId.trim(),
        reason: holdReason.trim(),
      }),
      "Reversible hold applied."
    );
    setHoldReason("");
  }

  async function releaseHold(hold: RiskHold) {
    const reason = (holdReleaseReasons[hold.id] || "").trim();
    if (!reason) {
      setError("Enter a release reason first.");
      return;
    }
    await runAction(
      () => api.post<CaseDetailType>(`/admin/cases/${caseId}/holds/${hold.id}/release`, { reason }),
      "Hold released."
    );
    setHoldReleaseReasons((prev) => ({ ...prev, [hold.id]: "" }));
  }

  async function decideAppeal(appealId: string, accepted: boolean) {
    const notes = (appealNotes[appealId] || "").trim();
    if (!notes) {
      setError("Enter decision notes first.");
      return;
    }
    await runAction(
      () => api.post<CaseDetailType>(`/admin/cases/${caseId}/appeals/${appealId}/decide`, {
        accepted,
        notes,
      }),
      accepted ? "Appeal accepted." : "Appeal rejected."
    );
    setAppealNotes((prev) => ({ ...prev, [appealId]: "" }));
  }

  async function linkSignal() {
    await runAction(
      () => api.post<CaseDetailType>(`/admin/cases/${caseId}/signals`, { signal_id: linkSignalId.trim() }),
      "Signal linked to case."
    );
    setLinkSignalId("");
  }

  if (!detail) {
    return (
      <div>
        <Link href={backHref} className="text-sm text-teal underline">{backLabel}</Link>
        {error ? (
          <div className="mt-6"><ErrorBanner message={error} /></div>
        ) : (
          <p className="mt-6 text-ink/50 text-sm">Loading case…</p>
        )}
      </div>
    );
  }

  const isClosed = detail.status === "CLOSED";
  const transitions = ADMIN_TRANSITION_TARGETS[detail.status] ?? [];
  const decisionAllowed = ["TRIAGE", "EVIDENCE_COLLECTION", "MERCHANT_RESPONSE", "DECISION"].includes(detail.status);
  const merchantResponseAllowed = ["OPEN", "TRIAGE", "EVIDENCE_COLLECTION", "MERCHANT_RESPONSE"].includes(detail.status);
  const appealAllowed = ["DECISION", "ACTION", "NO_ACTION"].includes(detail.status);
  const closeAllowed = ["ACTION", "NO_ACTION", "FINAL_REVIEW"].includes(detail.status);

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link href={backHref} className="text-sm text-teal underline">{backLabel}</Link>
        <div className="flex items-center gap-2 flex-wrap mt-3">
          <h1 className="font-display text-3xl">{detail.case_ref}</h1>
          <Badge tone={STATUS_TONE[detail.status]}>{detail.status}</Badge>
          <Badge tone="neutral">{detail.case_type.replace("_", " ")}</Badge>
          <Badge tone={detail.priority === "HIGH" || detail.priority === "URGENT" ? "danger" : "neutral"}>
            {detail.priority} priority
          </Badge>
        </div>
        <p className="text-sm text-ink/60 mt-1">
          {detail.restaurant_name ?? "No restaurant linked"} · Created {fmt(detail.created_at)} · Version {detail.version}
        </p>
        <p className="text-sm mt-3 whitespace-pre-wrap">{detail.summary}</p>
        {detail.resolution_outcome && (
          <Card className="mt-4 text-sm">
            <p className="font-medium">Resolution: {detail.resolution_outcome}</p>
            {detail.resolution_notes && <p className="text-ink/60 mt-1 whitespace-pre-wrap">{detail.resolution_notes}</p>}
            <p className="text-xs text-ink/40 mt-1">Decided {fmt(detail.decided_at)}</p>
          </Card>
        )}
        {detail.complaint && (
          <p className="text-xs text-ink/50 mt-2">
            Complaint category: {detail.complaint.category} · {detail.complaint.description}
          </p>
        )}
      </div>

      {error && <ErrorBanner message={error} />}
      {notice && <p className="text-sm text-success">{notice}</p>}

      <Card className="flex flex-col gap-2">
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <div>
            <p className="font-medium text-sm">Evidence chain</p>
            <p className="text-xs text-ink/50">
              {detail.evidence_chain.valid ? "Valid hash chain" : "BROKEN hash chain"} ·{" "}
              {detail.evidence_chain.evidence_count} item(s)
            </p>
            {verifyResult && <p className="text-xs text-ink/60 mt-1">{verifyResult}</p>}
          </div>
          <div className="flex items-center gap-2">
            <Badge tone={detail.evidence_chain.valid ? "success" : "danger"}>
              {detail.evidence_chain.valid ? "CHAIN VALID" : "CHAIN INVALID"}
            </Badge>
            {mode === "ADMIN" && (
              <Button variant="ghost" onClick={verifyChain} disabled={busy}>Verify chain</Button>
            )}
          </div>
        </div>
      </Card>

      {mode === "ADMIN" && detail.signals && detail.signals.length > 0 && (
        <section>
          <h2 className="font-display text-xl mb-3">Linked risk signals</h2>
          <div className="flex flex-col gap-2">
            {detail.signals.map((s) => (
              <Card key={s.id} className="text-sm">
                <div className="flex justify-between gap-3 flex-wrap">
                  <span className="font-mono text-xs">{s.signal_ref}</span>
                  <Badge tone={s.deterministic_guard ? "danger" : "saffron"}>
                    {s.deterministic_guard ? "DETERMINISTIC GUARD" : "ADVISORY"} · score {s.score}
                  </Badge>
                </div>
                <p className="font-medium mt-1">{s.rule_code} v{s.rule_version}</p>
                <p className="text-xs text-ink/50">
                  {s.threat_type} · {s.severity} · {s.status} · source {s.source_type}
                </p>
                <pre className="mt-2 text-xs text-ink/50 overflow-x-auto">
                  {JSON.stringify(s.provenance, null, 2)}
                </pre>
              </Card>
            ))}
          </div>
        </section>
      )}

      <section>
        <h2 className="font-display text-xl mb-3">Evidence ({detail.evidence.length})</h2>
        {detail.evidence.length === 0 ? (
          <EmptyState title="No evidence" body="Evidence added by the parties or admins appears here, hash-chained per case." />
        ) : (
          <div className="flex flex-col gap-3">
            {detail.evidence.map((ev) => (
              <Card key={ev.id} className="text-sm">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="font-medium">{ev.title || ev.evidence_type}</span>
                  <Badge tone="neutral">{ev.evidence_type}</Badge>
                  <Badge tone="neutral">{ev.visibility}</Badge>
                </div>
                <p className="text-xs text-ink/50 mt-1">
                  {ev.submitted_role} · {fmt(ev.created_at)} · hash {shortHash(ev.chain_hash)}
                </p>
                <p className="mt-2 whitespace-pre-wrap">{ev.content_text}</p>
                {ev.reference_ref && (
                  <p className="text-xs text-ink/50 mt-1 break-all">Ref: {ev.reference_ref}</p>
                )}
              </Card>
            ))}
          </div>
        )}
      </section>

      {detail.holds.length > 0 && (
        <section>
          <h2 className="font-display text-xl mb-3">Reversible holds</h2>
          <div className="flex flex-col gap-3">
            {detail.holds.map((hold) => (
              <Card key={hold.id} className="text-sm flex flex-col gap-2">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="font-mono text-xs">{hold.hold_ref}</span>
                  <Badge tone={hold.status === "ACTIVE" ? "danger" : "success"}>{hold.status}</Badge>
                  <Badge tone="saffron">{hold.scope}</Badge>
                </div>
                <p className="text-xs text-ink/50">
                  Target {hold.target_type} {hold.target_id} · {fmt(hold.created_at)}
                </p>
                <p>{hold.reason}</p>
                {hold.release_reason && (
                  <p className="text-xs text-ink/50">
                    Released {fmt(hold.released_at)}: {hold.release_reason}
                  </p>
                )}
                {mode === "ADMIN" && hold.status === "ACTIVE" && (
                  <div className="flex gap-2 items-end">
                    <Input
                      label="Release reason"
                      value={holdReleaseReasons[hold.id] || ""}
                      onChange={(e) => setHoldReleaseReasons((prev) => ({ ...prev, [hold.id]: e.target.value }))}
                    />
                    <Button variant="ghost" disabled={busy} onClick={() => releaseHold(hold)}>Release</Button>
                  </div>
                )}
              </Card>
            ))}
          </div>
        </section>
      )}

      {detail.appeals.length > 0 && (
        <section>
          <h2 className="font-display text-xl mb-3">Appeals</h2>
          <div className="flex flex-col gap-3">
            {detail.appeals.map((appeal) => (
              <Card key={appeal.id} className="text-sm flex flex-col gap-2">
                <div className="flex items-center gap-2 flex-wrap">
                  <Badge tone={appeal.status === "ACCEPTED" ? "success" : appeal.status === "REJECTED" ? "danger" : "saffron"}>
                    {appeal.status}
                  </Badge>
                  <span className="text-xs text-ink/50">{appeal.appellant_party} · {fmt(appeal.created_at)}</span>
                </div>
                <p className="whitespace-pre-wrap">{appeal.reason}</p>
                {appeal.decision_notes && (
                  <p className="text-xs text-ink/60">Decision: {appeal.decision_notes}</p>
                )}
                {mode === "ADMIN" && detail.status === "APPEAL" && ["PENDING", "UNDER_REVIEW"].includes(appeal.status) && (
                  <div className="flex flex-col gap-2 mt-2">
                    <Textarea
                      label="Appeal decision notes"
                      rows={2}
                      value={appealNotes[appeal.id] || ""}
                      onChange={(e) => setAppealNotes((prev) => ({ ...prev, [appeal.id]: e.target.value }))}
                    />
                    <div className="flex gap-2">
                      <Button variant="primary" disabled={busy} onClick={() => decideAppeal(appeal.id, true)}>
                        Accept appeal
                      </Button>
                      <Button variant="ghost" disabled={busy} onClick={() => decideAppeal(appeal.id, false)}>
                        Reject appeal
                      </Button>
                    </div>
                  </div>
                )}
              </Card>
            ))}
          </div>
        </section>
      )}

      <section>
        <h2 className="font-display text-xl mb-3">Timeline</h2>
        <div className="flex flex-col gap-2">
          {detail.actions.map((a) => (
            <Card key={a.id} className="text-sm">
              <div className="flex justify-between gap-3 flex-wrap">
                <span className="font-medium">{a.action}</span>
                <span className="text-xs text-ink/40">{fmt(a.created_at)}</span>
              </div>
              <p className="text-xs text-ink/50">
                {a.actor_role}
                {a.from_status || a.to_status
                  ? ` · ${a.from_status ?? "—"} → ${a.to_status ?? "—"}`
                  : ""}
              </p>
              {a.notes && <p className="mt-1 whitespace-pre-wrap">{a.notes}</p>}
            </Card>
          ))}
        </div>
      </section>

      {detail.notifications.length > 0 && (
        <section>
          <h2 className="font-display text-xl mb-3">Notifications (in-app)</h2>
          <div className="flex flex-col gap-2">
            {detail.notifications.map((n) => (
              <Card key={n.id} className="text-sm">
                <div className="flex justify-between gap-3 flex-wrap">
                  <span className="font-medium">{n.title}</span>
                  <span className="text-xs text-ink/40">{fmt(n.created_at)}</span>
                </div>
                <p className="text-xs text-ink/60 mt-1">{n.body}</p>
              </Card>
            ))}
          </div>
        </section>
      )}

      {!isClosed && (
        <section>
          <h2 className="font-display text-xl mb-3">Actions</h2>
          <div className="flex flex-col gap-4">
            {mode === "ADMIN" && transitions.length > 0 && (
              <Card className="flex flex-col gap-3">
                <p className="font-medium text-sm">Transition case</p>
                <div className="flex gap-2 items-end flex-wrap">
                  <label className="flex flex-col gap-1 text-sm">
                    <span className="text-ink/70">Next status</span>
                    <select
                      value={transitionStatus}
                      onChange={(e) => setTransitionStatus(e.target.value)}
                      className="px-4 py-2.5 rounded-xl border border-line bg-paper"
                    >
                      <option value="">Select…</option>
                      {transitions.map((s) => <option key={s} value={s}>{s}</option>)}
                    </select>
                  </label>
                  <div className="flex-1 min-w-48">
                    <Input label="Transition notes" value={transitionNotes} onChange={(e) => setTransitionNotes(e.target.value)} />
                  </div>
                  <Button disabled={busy || !transitionStatus} onClick={submitTransition}>Transition</Button>
                </div>
              </Card>
            )}

            {mode === "ADMIN" && decisionAllowed && (
              <Card className="flex flex-col gap-3">
                <p className="font-medium text-sm">Record decision</p>
                <label className="flex flex-col gap-1 text-sm">
                  <span className="text-ink/70">Outcome</span>
                  <select
                    value={decisionOutcome}
                    onChange={(e) => setDecisionOutcome(e.target.value)}
                    className="px-4 py-2.5 rounded-xl border border-line bg-paper"
                  >
                    {DECISION_OUTCOMES.map((o) => <option key={o} value={o}>{o}</option>)}
                  </select>
                </label>
                <Textarea
                  label="Decision notes"
                  rows={2}
                  value={decisionNotes}
                  onChange={(e) => setDecisionNotes(e.target.value)}
                />
                <p className="text-xs text-ink/50">
                  No automatic fines, fund seizure or permanent bans. Holds are reversible and appealable.
                </p>
                <div>
                  <Button disabled={busy || !decisionNotes.trim()} onClick={submitDecision}>Record decision</Button>
                </div>
              </Card>
            )}

            {mode === "ADMIN" && closeAllowed && (
              <Card className="flex flex-col gap-3">
                <p className="font-medium text-sm">Close case</p>
                <Textarea label="Close notes" rows={2} value={closeNotes} onChange={(e) => setCloseNotes(e.target.value)} />
                <div>
                  <Button variant="ghost" disabled={busy} onClick={submitClose}>Close case</Button>
                </div>
              </Card>
            )}

            {mode === "ADMIN" && (
              <Card className="flex flex-col gap-3">
                <p className="font-medium text-sm">Apply reversible hold</p>
                <div className="grid md:grid-cols-2 gap-3">
                  <label className="flex flex-col gap-1 text-sm">
                    <span className="text-ink/70">Scope</span>
                    <select
                      value={holdScope}
                      onChange={(e) => setHoldScope(e.target.value as RiskHoldScope)}
                      className="px-4 py-2.5 rounded-xl border border-line bg-paper"
                    >
                      {HOLD_SCOPES.map((s) => <option key={s} value={s}>{s}</option>)}
                    </select>
                  </label>
                  <label className="flex flex-col gap-1 text-sm">
                    <span className="text-ink/70">Target type</span>
                    <select
                      value={holdTargetType}
                      onChange={(e) => setHoldTargetType(e.target.value as "DINER" | "RESTAURANT")}
                      className="px-4 py-2.5 rounded-xl border border-line bg-paper"
                    >
                      <option value="DINER">DINER</option>
                      <option value="RESTAURANT">RESTAURANT</option>
                    </select>
                  </label>
                </div>
                <Input label="Target user/restaurant ID" value={holdTargetId} onChange={(e) => setHoldTargetId(e.target.value)} />
                <Input label="Reason" value={holdReason} onChange={(e) => setHoldReason(e.target.value)} />
                <div>
                  <Button variant="secondary" disabled={busy || !holdTargetId.trim() || !holdReason.trim()} onClick={submitHold}>
                    Apply hold
                  </Button>
                </div>
              </Card>
            )}

            {mode === "ADMIN" && (
              <Card className="flex flex-col gap-3">
                <p className="font-medium text-sm">Link risk signal</p>
                <div className="flex gap-2 items-end">
                  <div className="flex-1">
                    <Input label="Signal ID" value={linkSignalId} onChange={(e) => setLinkSignalId(e.target.value)} />
                  </div>
                  <Button variant="ghost" disabled={busy || !linkSignalId.trim()} onClick={linkSignal}>Link signal</Button>
                </div>
              </Card>
            )}

            {mode === "MERCHANT" && merchantResponseAllowed && (
              <Card className="flex flex-col gap-3">
                <p className="font-medium text-sm">Merchant response</p>
                <Textarea
                  label="Response message"
                  rows={3}
                  value={responseMessage}
                  onChange={(e) => setResponseMessage(e.target.value)}
                />
                <Input label="Reference (optional)" value={responseRef} onChange={(e) => setResponseRef(e.target.value)} />
                <div>
                  <Button disabled={busy || !responseMessage.trim()} onClick={submitMerchantResponse}>
                    Submit response
                  </Button>
                </div>
              </Card>
            )}

            {mode !== "ADMIN" && appealAllowed && (
              <Card className="flex flex-col gap-3">
                <p className="font-medium text-sm">File an appeal</p>
                <Textarea
                  label="Appeal reason"
                  rows={3}
                  value={appealReason}
                  onChange={(e) => setAppealReason(e.target.value)}
                />
                <div>
                  <Button variant="secondary" disabled={busy || !appealReason.trim()} onClick={submitAppeal}>
                    File appeal
                  </Button>
                </div>
              </Card>
            )}

            <Card className="flex flex-col gap-3">
              <p className="font-medium text-sm">Add evidence</p>
              <div className="grid md:grid-cols-2 gap-3">
                <label className="flex flex-col gap-1 text-sm">
                  <span className="text-ink/70">Evidence type</span>
                  <select
                    value={evidenceType}
                    onChange={(e) => setEvidenceType(e.target.value)}
                    className="px-4 py-2.5 rounded-xl border border-line bg-paper"
                  >
                    {evidenceKinds.map((k) => <option key={k} value={k}>{k}</option>)}
                  </select>
                </label>
                {mode === "ADMIN" && (
                  <label className="flex flex-col gap-1 text-sm">
                    <span className="text-ink/70">Visibility</span>
                    <select
                      value={evidenceVisibility}
                      onChange={(e) => setEvidenceVisibility(e.target.value)}
                      className="px-4 py-2.5 rounded-xl border border-line bg-paper"
                    >
                      <option value="ALL_PARTIES">ALL_PARTIES</option>
                      <option value="ADMIN_ONLY">ADMIN_ONLY</option>
                      <option value="MERCHANT_ONLY">MERCHANT_ONLY</option>
                    </select>
                  </label>
                )}
              </div>
              <Input label="Title" value={evidenceTitle} onChange={(e) => setEvidenceTitle(e.target.value)} />
              <Textarea
                label="Content"
                rows={3}
                value={evidenceContent}
                onChange={(e) => setEvidenceContent(e.target.value)}
              />
              <Input
                label="Reference (http/https link or record ref)"
                value={evidenceRef}
                onChange={(e) => setEvidenceRef(e.target.value)}
              />
              <div>
                <Button disabled={busy || !evidenceContent.trim()} onClick={submitEvidence}>
                  Add evidence
                </Button>
              </div>
            </Card>
          </div>
        </section>
      )}
    </div>
  );
}
