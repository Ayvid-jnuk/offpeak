"use client";

import { useEffect, useRef, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { QRCodeSVG } from "qrcode.react";
import { api, ApiError } from "@/lib/api";
import type { CheckoutResponse, Claim, Offer, SimulatedOutcome } from "@/lib/types";
import { cents } from "@/lib/types";
import { Badge, Button, Card, ErrorBanner, Input } from "@/components/ui";

function newIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `sim-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export default function ClaimDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [claim, setClaim] = useState<Claim | null>(null);
  const [offer, setOffer] = useState<Offer | null>(null);
  const [billAmount, setBillAmount] = useState("1200.00");
  const [simulatedOutcome, setSimulatedOutcome] = useState<SimulatedOutcome>("SUCCESS");
  const [result, setResult] = useState<CheckoutResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const idempotencyKey = useRef<string | null>(null);

  async function refresh() {
    const c = await api.get<Claim>(`/claims/${params.id}`);
    setClaim(c);
    const o = await api.get<Offer>(`/offers/${c.offer_id}`);
    setOffer(o);
  }

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    refresh().catch(() => setError("Couldn't load this claim"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.id]);

  async function checkout() {
    if (!claim) return;
    const parsed = Number.parseFloat(billAmount);
    if (!Number.isFinite(parsed) || parsed <= 0) {
      setError("Enter a valid bill total in NPR");
      return;
    }
    setError(null);
    setLoading(true);
    if (!idempotencyKey.current) idempotencyKey.current = newIdempotencyKey();
    try {
      const original_amount_cents = Math.round(parsed * 100);
      const response = await api.post<CheckoutResponse>("/transactions", {
        claim_id: claim.id,
        original_amount_cents,
        merchant_idempotency_key: idempotencyKey.current,
        simulated_outcome: simulatedOutcome,
      });
      setResult(response);
      if (response.payment_status === "FAILED") {
        idempotencyKey.current = null;
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Simulated checkout failed");
      if (e instanceof ApiError) idempotencyKey.current = null;
    } finally {
      setLoading(false);
    }
  }

  if (!claim || !offer) return <p className="text-ink/50 text-sm">Loading…</p>;

  const txn = result?.transaction ?? null;

  return (
    <div>
      <button onClick={() => router.back()} className="text-sm text-ink/50 mb-4">← Back</button>
      <h1 className="font-display text-2xl mb-1">{offer.title}</h1>
      <div className="mb-4"><Badge tone={claim.status === "REDEEMED" ? "success" : "saffron"}>{claim.status}</Badge></div>

      <Card className="flex flex-col items-center gap-4 mb-6">
        <QRCodeSVG value={claim.redemption_code} size={160} />
        <p className="font-mono text-lg tracking-wide">{claim.redemption_code}</p>
        <p className="text-xs text-ink/50 text-center">
          Show this code to restaurant staff to redeem your {offer.discount_percent}% discount.
        </p>
      </Card>

      {error && <div className="mb-4"><ErrorBanner message={error} /></div>}

      {result ? (
        <Card className="flex flex-col gap-3 text-sm mb-4 border-saffron/50">
          <div className="flex items-center justify-between gap-2">
            <p className="font-display text-xl">Staging simulated checkout</p>
            <Badge tone={result.payment_status === "FAILED" ? "danger" : result.payment_status === "UNKNOWN" ? "saffron" : "success"}>
              {result.payment_status}
            </Badge>
          </div>
          <p className="text-xs font-medium text-saffron-deep">{result.simulation_label}</p>
          <p className="text-xs text-ink/50">
            Simulated intent: <span className="font-mono">{result.payment_intent_id}</span>
            {result.replayed ? " (idempotent replay — nothing duplicated)" : ""}
          </p>

          {txn ? (
            <div className="flex flex-col gap-2 mt-2">
              <p className="font-medium">SIMULATED payment complete — no real money moved.</p>
              <div className="flex justify-between"><span className="text-ink/60">Original bill</span><span>{cents(txn.original_amount_cents)}</span></div>
              <div className="flex justify-between"><span className="text-ink/60">Discount</span><span>-{cents(txn.discount_amount_cents)}</span></div>
              <div className="flex justify-between font-semibold"><span>Simulated amount</span><span>{cents(txn.final_amount_cents)}</span></div>
              <div className="border-t border-line my-2" />
              <div className="flex justify-between text-ink/50"><span>Simulated platform commission</span><span>{cents(txn.platform_commission_cents)}</span></div>
              <div className="flex justify-between text-ink/50"><span>Simulated restaurant payable</span><span>{cents(txn.restaurant_payout_cents)}</span></div>
              <p className="text-xs text-ink/50">
                {txn.plan_type ?? "PLAN"} · contract {txn.plan_contract_version ?? "n/a"} · {txn.currency} · {txn.status}
              </p>
              {result.reward_entitlement && (
                <div className="mt-2 rounded-xl border border-success/30 bg-success/10 p-3 text-xs">
                  <p className="font-semibold text-success">
                    SIMULATED {result.reward_entitlement.tier} reward issued — no real reward value.
                  </p>
                  <p className="text-ink/60">
                    {result.reward_entitlement.benefit_key} · period {result.reward_entitlement.period} ·
                    budget cost {cents(result.reward_entitlement.cost_cents)}. Claim it in your Wallet.
                  </p>
                </div>
              )}
            </div>
          ) : result.payment_status === "UNKNOWN" ? (
            <p className="text-ink/70">
              Simulated provider timeout — payment is UNKNOWN and must be reconciled.
              No ledger entry, transaction or reward was created, and this is not
              treated as a failure.
            </p>
          ) : (
            <p className="text-ink/70">
              Simulated payment FAILED — no money moved, and no ledger entry,
              transaction or reward was created.
            </p>
          )}
        </Card>
      ) : claim.status === "REDEEMED" ? (
        <Card className="flex flex-col gap-3 border-saffron/50">
          <p className="font-medium text-sm">Simulated checkout (staging only)</p>
          <p className="text-xs text-ink/60">
            This is a staging simulation. No payment provider is called and no real
            money moves; all amounts are integer NPR paisa.
          </p>
          <Input
            label="Bill total before discount (NPR)"
            type="number"
            step="0.01"
            value={billAmount}
            onChange={(e) => setBillAmount(e.target.value)}
          />
          <label className="flex flex-col gap-1.5 text-sm">
            <span className="text-ink/70">Simulated provider outcome</span>
            <select
              value={simulatedOutcome}
              onChange={(e) => setSimulatedOutcome(e.target.value as SimulatedOutcome)}
              className="px-4 py-2.5 rounded-xl border border-line bg-paper focus:bg-paper-raised outline-none"
            >
              <option value="SUCCESS">SUCCESS — simulated completion</option>
              <option value="FAILURE">FAILURE — simulated decline</option>
              <option value="UNKNOWN">UNKNOWN — simulated timeout to reconcile</option>
            </select>
          </label>
          <Button onClick={checkout} disabled={loading}>
            {loading ? "Simulating…" : `Simulate ${offer.discount_percent}% off payment — no real charge`}
          </Button>
        </Card>
      ) : (
        <p className="text-sm text-ink/60 text-center">
          Waiting for the restaurant to redeem this code at your table.
        </p>
      )}
    </div>
  );
}
