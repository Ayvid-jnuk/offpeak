"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type {
  IntegrityScanResult, RiskDecision, RiskHold, RiskHoldScope, RiskRuleVersion,
  RiskSeverity, RiskSignal, RiskSignalStatus, ThreatRegister,
} from "@/lib/types";
import { Badge, Button, Card, EmptyState, ErrorBanner, Input, Textarea } from "@/components/ui";

const SIGNAL_STATUSES: RiskSignalStatus[] = ["OPEN", "REVIEWED", "DISMISSED", "ESCALATED", "CASE_LINKED"];
const SEVERITIES: RiskSeverity[] = ["LOW", "MEDIUM", "HIGH", "CRITICAL"];
const HOLD_SCOPES: RiskHoldScope[] = [
  "REWARD_EARNING", "REWARD_REDEMPTION", "PAYMENT_SETTLEMENT", "OFFER_PUBLISHING",
];

function severityTone(severity: RiskSeverity): "neutral" | "success" | "danger" | "saffron" {
  if (severity === "CRITICAL" || severity === "HIGH") return "danger";
  if (severity === "MEDIUM") return "saffron";
  return "neutral";
}

export default function AdminRiskPage() {
  const [register, setRegister] = useState<ThreatRegister | null>(null);
  const [rules, setRules] = useState<RiskRuleVersion[] | null>(null);
  const [signals, setSignals] = useState<RiskSignal[] | null>(null);
  const [decisions, setDecisions] = useState<RiskDecision[] | null>(null);
  const [holds, setHolds] = useState<RiskHold[] | null>(null);
  const [scan, setScan] = useState<IntegrityScanResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [filterStatus, setFilterStatus] = useState("");
  const [filterRule, setFilterRule] = useState("");

  const [ruleCode, setRuleCode] = useState("");
  const [ruleVersion, setRuleVersion] = useState("");
  const [ruleName, setRuleName] = useState("");
  const [ruleThreat, setRuleThreat] = useState("");
  const [ruleScore, setRuleScore] = useState("10");
  const [ruleSeverity, setRuleSeverity] = useState<RiskSeverity>("LOW");
  const [ruleDeterministic, setRuleDeterministic] = useState(false);
  const [ruleConfig, setRuleConfig] = useState("{}");

  const [signalNotes, setSignalNotes] = useState<Record<string, string>>({});

  const [holdScope, setHoldScope] = useState<RiskHoldScope>("REWARD_EARNING");
  const [holdTargetType, setHoldTargetType] = useState<"DINER" | "RESTAURANT">("DINER");
  const [holdTargetId, setHoldTargetId] = useState("");
  const [holdRestaurantId, setHoldRestaurantId] = useState("");
  const [holdReason, setHoldReason] = useState("");
  const [holdReleaseReasons, setHoldReleaseReasons] = useState<Record<string, string>>({});

  const load = useCallback(() => {
    api.get<ThreatRegister>("/admin/risk/threat-register").then(setRegister).catch(() => null);
    api.get<RiskRuleVersion[]>("/admin/risk/rules").then(setRules).catch(() => setRules([]));
    const params = new URLSearchParams();
    if (filterStatus) params.set("status", filterStatus);
    if (filterRule.trim()) params.set("rule_code", filterRule.trim().toUpperCase());
    const q = params.toString();
    api.get<RiskSignal[]>(`/admin/risk/signals${q ? `?${q}` : ""}`).then(setSignals).catch(() => setSignals([]));
    api.get<RiskDecision[]>("/admin/risk/decisions").then(setDecisions).catch(() => setDecisions([]));
    api.get<RiskHold[]>("/admin/risk/holds").then(setHolds).catch(() => setHolds([]));
  }, [filterStatus, filterRule]);

  useEffect(() => {
    load();
  }, [load]);

  async function runAction(fn: () => Promise<void>, message: string) {
    setError(null);
    setNotice(null);
    setBusy(true);
    try {
      await fn();
      setNotice(message);
      load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Action failed");
    } finally {
      setBusy(false);
    }
  }

  async function publishRule() {
    let config: Record<string, unknown>;
    try {
      const parsed = JSON.parse(ruleConfig || "{}");
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new Error("config must be a JSON object");
      }
      config = parsed as Record<string, unknown>;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Config must be valid JSON object");
      return;
    }
    await runAction(async () => {
      await api.post("/admin/risk/rules", {
        rule_code: ruleCode.trim().toUpperCase(),
        version: ruleVersion.trim(),
        name: ruleName.trim() || undefined,
        threat_type: ruleThreat.trim().toUpperCase() || undefined,
        score: Number.parseInt(ruleScore, 10),
        severity: ruleSeverity,
        deterministic_guard: ruleDeterministic,
        config,
      });
      setRuleCode("");
      setRuleVersion("");
      setRuleName("");
      setRuleThreat("");
      setRuleScore("10");
      setRuleSeverity("LOW");
      setRuleDeterministic(false);
      setRuleConfig("{}");
    }, "Rule version published.");
  }

  async function reviewSignal(id: string, status: RiskSignalStatus) {
    await runAction(async () => {
      await api.post(`/admin/risk/signals/${id}/review`, {
        status,
        notes: (signalNotes[id] || "").trim() || undefined,
      });
    }, `Signal marked ${status}.`);
  }

  async function createHold() {
    await runAction(async () => {
      await api.post("/admin/risk/holds", {
        scope: holdScope,
        target_type: holdTargetType,
        target_id: holdTargetId.trim(),
        restaurant_id: holdRestaurantId.trim() || undefined,
        reason: holdReason.trim(),
      });
      setHoldTargetId("");
      setHoldRestaurantId("");
      setHoldReason("");
    }, "Reversible hold applied.");
  }

  async function releaseHold(id: string) {
    const reason = (holdReleaseReasons[id] || "").trim();
    if (!reason) {
      setError("Enter a release reason first.");
      return;
    }
    await runAction(async () => {
      await api.post(`/admin/risk/holds/${id}/release`, { reason });
      setHoldReleaseReasons((prev) => ({ ...prev, [id]: "" }));
    }, "Hold released.");
  }

  async function runIntegrityScan() {
    setError(null);
    setNotice(null);
    setBusy(true);
    try {
      const result = await api.post<IntegrityScanResult>("/admin/risk/integrity-scan");
      setScan(result);
      setNotice(
        `Integrity scan complete: ${result.signals_created} new signal(s). Scores remain advisory.`
      );
      load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Integrity scan failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-8">
      <div>
        <h1 className="font-display text-3xl">Risk & integrity</h1>
        <p className="text-sm text-ink/60 mt-1">
          Versioned server-side rules, provenance-rich signals, explainable decisions and reversible holds.
          Risk scores alone never trigger irreversible punishment.
        </p>
      </div>

      {error && <ErrorBanner message={error} />}
      {notice && <p className="text-sm text-success">{notice}</p>}

      <section className="flex flex-col gap-3">
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <h2 className="font-display text-xl">Integrity scan & holds</h2>
          <Button onClick={runIntegrityScan} disabled={busy}>
            {busy ? "Working…" : "Run integrity scan"}
          </Button>
        </div>
        {scan && (
          <Card className="text-sm">
            <p className="font-medium">Scan result ({new Date(scan.scanned_at).toLocaleString()})</p>
            <p className="text-xs text-ink/60 mt-1">{scan.note}</p>
            <p className="text-xs text-ink/50 mt-2">
              Signals created: {scan.signals_created} · Scanned: {JSON.stringify(scan.checked)}
            </p>
          </Card>
        )}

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
          <div className="grid md:grid-cols-2 gap-3">
            <Input label="Target ID" value={holdTargetId} onChange={(e) => setHoldTargetId(e.target.value)} />
            <Input label="Restaurant ID (optional)" value={holdRestaurantId} onChange={(e) => setHoldRestaurantId(e.target.value)} />
          </div>
          <Input label="Reason (notice is shown to the affected party)" value={holdReason} onChange={(e) => setHoldReason(e.target.value)} />
          <div>
            <Button variant="secondary" disabled={busy || !holdTargetId.trim() || !holdReason.trim()} onClick={createHold}>
              Apply reversible hold
            </Button>
          </div>
        </Card>

        {holds && holds.length > 0 ? (
          <div className="flex flex-col gap-2">
            {holds.map((hold) => (
              <Card key={hold.id} className="text-sm flex flex-col gap-2">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="font-mono text-xs">{hold.hold_ref}</span>
                  <Badge tone={hold.status === "ACTIVE" ? "danger" : "success"}>{hold.status}</Badge>
                  <Badge tone="saffron">{hold.scope}</Badge>
                  <Badge tone="neutral">{hold.is_reversible ? "REVERSIBLE" : "NON-REVERSIBLE"}</Badge>
                </div>
                <p className="text-xs text-ink/50">
                  {hold.target_type} {hold.target_id} · {new Date(hold.created_at).toLocaleString()}
                  {hold.case_id ? ` · case ${hold.case_id.slice(0, 8)}` : ""}
                </p>
                <p>{hold.reason}</p>
                {hold.release_reason && (
                  <p className="text-xs text-ink/50">
                    Released {hold.released_at ? new Date(hold.released_at).toLocaleString() : ""}: {hold.release_reason}
                  </p>
                )}
                {hold.status === "ACTIVE" && (
                  <div className="flex gap-2 items-end">
                    <Input
                      label="Release reason"
                      value={holdReleaseReasons[hold.id] || ""}
                      onChange={(e) => setHoldReleaseReasons((prev) => ({ ...prev, [hold.id]: e.target.value }))}
                    />
                    <Button variant="ghost" disabled={busy} onClick={() => releaseHold(hold.id)}>Release</Button>
                  </div>
                )}
              </Card>
            ))}
          </div>
        ) : (
          <p className="text-sm text-ink/50">No holds applied.</p>
        )}
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="font-display text-xl">Risk signals</h2>
        <div className="flex gap-3 items-end flex-wrap">
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-ink/70">Status</span>
            <select
              value={filterStatus}
              onChange={(e) => setFilterStatus(e.target.value)}
              className="px-4 py-2 rounded-xl border border-line bg-paper"
            >
              <option value="">All</option>
              {SIGNAL_STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </label>
          <Input
            label="Rule code"
            value={filterRule}
            onChange={(e) => setFilterRule(e.target.value)}
            placeholder="e.g. DUPLICATE_TRANSACTION_RECORD"
          />
        </div>
        {signals && signals.length === 0 && (
          <EmptyState title="No signals" body="No risk signals match the current filter. Signals are created by payment, refund, reward, replay and integrity checks." />
        )}
        <div className="flex flex-col gap-2">
          {signals?.map((s) => (
            <Card key={s.id} className="text-sm flex flex-col gap-2">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="font-mono text-xs">{s.signal_ref}</span>
                  <Badge tone={severityTone(s.severity)}>{s.severity}</Badge>
                  <Badge tone={s.deterministic_guard ? "danger" : "saffron"}>
                    {s.deterministic_guard ? "DETERMINISTIC GUARD" : "ADVISORY"}
                  </Badge>
                  <Badge tone="neutral">{s.status}</Badge>
                </div>
                <span className="font-medium">Score {s.score}</span>
              </div>
              <p className="font-medium">{s.rule_code} v{s.rule_version}</p>
              <p className="text-xs text-ink/50">
                {s.threat_type} · source {s.source_type}
                {s.source_id ? ` ${s.source_id.slice(0, 24)}` : ""} · {new Date(s.detected_at).toLocaleString()}
              </p>
              <div className="grid md:grid-cols-2 gap-2">
                <pre className="text-xs text-ink/50 overflow-x-auto bg-paper rounded-lg p-2">
                  {JSON.stringify(s.evidence, null, 2)}
                </pre>
                <pre className="text-xs text-ink/50 overflow-x-auto bg-paper rounded-lg p-2">
                  {JSON.stringify(s.provenance, null, 2)}
                </pre>
              </div>
              {s.status !== "CASE_LINKED" && (
                <div className="flex flex-col gap-2 border-t border-line pt-2">
                  {s.review_notes && (
                    <p className="text-xs text-ink/50">Last review note: {s.review_notes}</p>
                  )}
                  <Input
                    placeholder="Review notes (optional)"
                    value={signalNotes[s.id] || ""}
                    onChange={(e) => setSignalNotes((prev) => ({ ...prev, [s.id]: e.target.value }))}
                  />
                  <div className="flex gap-2 flex-wrap">
                    <Button variant="ghost" disabled={busy} onClick={() => reviewSignal(s.id, "REVIEWED")}>Reviewed</Button>
                    <Button variant="ghost" disabled={busy} onClick={() => reviewSignal(s.id, "ESCALATED")}>Escalate</Button>
                    <Button variant="ghost" disabled={busy} onClick={() => reviewSignal(s.id, "DISMISSED")}>Dismiss</Button>
                  </div>
                </div>
              )}
            </Card>
          ))}
        </div>
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="font-display text-xl">Explainable decisions</h2>
        {decisions && decisions.length === 0 && (
          <p className="text-sm text-ink/50">No decisions recorded yet.</p>
        )}
        <div className="flex flex-col gap-2">
          {decisions?.map((d) => (
            <Card key={d.id} className="text-sm">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="font-mono text-xs">{d.decision_ref}</span>
                <Badge tone={d.is_advisory ? "saffron" : "danger"}>
                  {d.is_advisory ? "ADVISORY" : d.applied_action}
                </Badge>
                <span className="text-xs text-ink/50">
                  {d.subject_type} {d.subject_id.slice(0, 8)} · score {d.risk_score}
                </span>
              </div>
              <p className="mt-1">{d.rationale}</p>
              <p className="text-xs text-ink/50 mt-1">
                Recommendation: {d.recommendation} · Applied: {d.applied_action} · Rules:{" "}
                {d.rule_versions.join(", ") || "—"} · Human review: {d.requires_human_review ? "yes" : "no"}
              </p>
              <p className="text-xs text-ink/40 mt-1">{new Date(d.created_at).toLocaleString()}</p>
            </Card>
          ))}
        </div>
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="font-display text-xl">Versioned rules</h2>
        <Card className="flex flex-col gap-3">
          <p className="font-medium text-sm">Publish a new rule version</p>
          <p className="text-xs text-ink/50">
            Versions are immutable: publishing a new version for a rule code supersedes the prior active version.
          </p>
          <div className="grid md:grid-cols-2 gap-3">
            <Input label="Rule code" value={ruleCode} onChange={(e) => setRuleCode(e.target.value)} placeholder="DUPLICATE_TRANSACTION_RECORD" />
            <Input label="Version" value={ruleVersion} onChange={(e) => setRuleVersion(e.target.value)} placeholder="v2" />
            <Input label="Name (optional)" value={ruleName} onChange={(e) => setRuleName(e.target.value)} />
            <Input label="Threat type (optional)" value={ruleThreat} onChange={(e) => setRuleThreat(e.target.value)} />
            <Input label="Score (0-100)" type="number" min={0} max={100} value={ruleScore} onChange={(e) => setRuleScore(e.target.value)} />
            <label className="flex flex-col gap-1 text-sm">
              <span className="text-ink/70">Severity</span>
              <select
                value={ruleSeverity}
                onChange={(e) => setRuleSeverity(e.target.value as RiskSeverity)}
                className="px-4 py-2.5 rounded-xl border border-line bg-paper"
              >
                {SEVERITIES.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </label>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={ruleDeterministic}
              onChange={(e) => setRuleDeterministic(e.target.checked)}
            />
            <span>Deterministic integrity guard (may only apply explicitly reversible holds)</span>
          </label>
          <Textarea
            label="Config JSON"
            rows={3}
            value={ruleConfig}
            onChange={(e) => setRuleConfig(e.target.value)}
            className="font-mono text-xs"
          />
          <div>
            <Button disabled={busy || !ruleCode.trim() || !ruleVersion.trim()} onClick={publishRule}>
              Publish rule version
            </Button>
          </div>
        </Card>

        <div className="flex flex-col gap-2">
          {rules?.map((r) => (
            <Card key={r.id} className="text-sm">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="font-mono text-xs">{r.rule_code}</span>
                <Badge tone={r.is_active ? "success" : "neutral"}>{r.is_active ? "ACTIVE" : "SUPERSEDED"}</Badge>
                <Badge tone="neutral">v{r.version}</Badge>
                <Badge tone={r.deterministic_guard ? "danger" : "saffron"}>
                  {r.deterministic_guard ? "DETERMINISTIC GUARD" : "ADVISORY"}
                </Badge>
                <span className="text-xs text-ink/50">{r.default_severity} · score {r.score}</span>
              </div>
              <p className="font-medium mt-1">{r.name}</p>
              <p className="text-xs text-ink/50">{r.description}</p>
              <p className="text-xs text-ink/40 mt-1">
                Threat: {r.threat_type} · effective {new Date(r.effective_from).toLocaleDateString()}
              </p>
            </Card>
          ))}
        </div>
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="font-display text-xl">Threat register</h2>
        {register && (
          <p className="text-xs text-ink/50">Version {register.version} · {register.note}</p>
        )}
        <div className="flex flex-col gap-2">
          {register?.threats.map((t) => (
            <Card key={t.threat_type} className="text-sm">
              <div className="flex items-center gap-2 flex-wrap">
                <Badge tone="neutral">{t.threat_type}</Badge>
                <span className="font-medium">{t.title}</span>
              </div>
              <p className="text-xs text-ink/60 mt-1"><span className="font-medium">Prevention:</span> {t.prevention}</p>
              <p className="text-xs text-ink/60"><span className="font-medium">Detection:</span> {t.detection}</p>
              <p className="text-xs text-ink/60"><span className="font-medium">Enforcement:</span> {t.enforcement}</p>
              <p className="text-xs text-ink/40 mt-1 font-mono">{t.rule_codes.join(" · ")}</p>
            </Card>
          ))}
        </div>
      </section>
    </div>
  );
}
