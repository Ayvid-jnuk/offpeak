"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { DinerRewardsOverview, LoyaltyAccount, RewardEntitlement } from "@/lib/types";
import { cents } from "@/lib/types";
import { Badge, Button, Card, ErrorBanner } from "@/components/ui";

const POINTS_PER_CREDIT = 500;

const TIER_TONE: Record<string, "neutral" | "success" | "saffron" | "danger"> = {
  NEWCOMER: "neutral",
  SILVER: "neutral",
  GOLD: "saffron",
  PLATINUM: "success",
};

const ENTITLEMENT_TONE: Record<RewardEntitlement["status"], "neutral" | "success" | "saffron" | "danger"> = {
  RESERVED_BUDGET: "neutral",
  ISSUED: "saffron",
  CLAIMED: "success",
  REDEEMED: "neutral",
  EXPIRED: "danger",
  CANCELLED: "danger",
};

export default function WalletPage() {
  const [account, setAccount] = useState<LoyaltyAccount | null>(null);
  const [rewards, setRewards] = useState<DinerRewardsOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [redeeming, setRedeeming] = useState(false);
  const [claimingId, setClaimingId] = useState<string | null>(null);

  const loadRewards = useCallback(() => {
    api.get<DinerRewardsOverview>("/loyalty/rewards")
      .then(setRewards)
      .catch(() => setError("Couldn't load your simulated rewards"));
  }, []);

  const loadAccount = useCallback(() => {
    api.get<LoyaltyAccount>("/loyalty")
      .then(setAccount)
      .catch(() => setError("Couldn't load your wallet"));
  }, []);

  useEffect(() => {
    loadAccount();
    loadRewards();
  }, [loadAccount, loadRewards]);

  async function redeem() {
    setError(null);
    setRedeeming(true);
    try {
      await api.post("/loyalty/redeem", { points: POINTS_PER_CREDIT });
      loadAccount();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't redeem points");
    } finally {
      setRedeeming(false);
    }
  }

  async function claimReward(entitlementId: string) {
    setError(null);
    setClaimingId(entitlementId);
    try {
      await api.post(`/loyalty/rewards/${entitlementId}/claim`);
      loadRewards();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't claim this simulated reward");
    } finally {
      setClaimingId(null);
    }
  }

  if (!account) return <p className="text-ink/50 text-sm">Loading…</p>;

  const canRedeem = account.points_balance >= POINTS_PER_CREDIT;
  const progress = Math.min(100, (account.points_balance % POINTS_PER_CREDIT) / POINTS_PER_CREDIT * 100);
  const credit = cents(1000);

  return (
    <div>
      <h1 className="font-display text-3xl mb-6">Wallet</h1>

      <Card className="bg-teal text-paper mb-4">
        <p className="text-sm text-paper/60 mb-1">Points balance (staging simulation)</p>
        <p className="font-display text-5xl mb-4">{account.points_balance}</p>
        <div className="h-2 rounded-full bg-paper/20 overflow-hidden mb-2">
          <div className="h-full bg-saffron" style={{ width: `${canRedeem ? 100 : progress}%` }} />
        </div>
        <p className="text-xs text-paper/60">
          {canRedeem
            ? `You have enough simulated points for a ${credit} simulated credit.`
            : `${POINTS_PER_CREDIT - (account.points_balance % POINTS_PER_CREDIT)} pts to your next ${credit} simulated credit`}
        </p>
      </Card>

      {error && <div className="mb-4"><ErrorBanner message={error} /></div>}

      <div className="grid grid-cols-2 gap-3 mb-6">
        <Card>
          <p className="text-xs text-ink/50 mb-1">Lifetime earned</p>
          <p className="font-display text-2xl">{account.lifetime_points_earned}</p>
        </Card>
        <Card>
          <p className="text-xs text-ink/50 mb-1">Available simulated credit</p>
          <p className="font-display text-2xl">{cents(account.credits_available_cents)}</p>
        </Card>
      </div>

      <Button onClick={redeem} disabled={!canRedeem || redeeming} className="w-full mb-8">
        {redeeming ? "Redeeming…" : `Redeem ${POINTS_PER_CREDIT} pts for ${credit} simulated credit`}
      </Button>

      <div className="mb-8">
        <div className="flex items-center justify-between mb-1">
          <p className="font-medium text-sm">Restaurant loyalty tiers</p>
          <Badge tone="saffron">SIMULATED</Badge>
        </div>
        <p className="text-xs text-ink/50 mb-3">
          Tier progress uses verified simulated payments only. No real money or rewards.
        </p>
        {!rewards ? (
          <p className="text-sm text-ink/50">Loading tiers…</p>
        ) : rewards.tiers.length === 0 ? (
          <p className="text-sm text-ink/50">No restaurants have loyalty programs yet.</p>
        ) : (
          <div className="flex flex-col gap-3">
            {rewards.tiers.map((t) => (
              <Card key={t.restaurant_id}>
                <div className="flex items-center justify-between mb-2">
                  <p className="font-medium text-sm">{t.restaurant_name}</p>
                  <Badge tone={TIER_TONE[t.tier] ?? "neutral"}>{t.tier}</Badge>
                </div>
                <div className="grid grid-cols-3 gap-2 text-xs">
                  {(["silver", "gold", "platinum"] as const).map((key) => {
                    const info = t.tiers?.[key];
                    if (!info) return null;
                    return (
                      <div key={key} className="rounded-lg border border-line px-2 py-1.5">
                        <p className="font-semibold uppercase">{key}</p>
                        <p className="text-ink/60">{info.visits}/{info.required_visits} visits</p>
                        <p className="text-ink/40">
                          {info.window_days}d window{info.min_span_days > 0 ? ` · ${info.min_span_days}d span` : ""}
                        </p>
                      </div>
                    );
                  })}
                </div>
                <p className="text-xs text-ink/40 mt-2">
                  Policy {t.policy_version} · {t.qualifying_visits_total} qualifying visit(s) total
                </p>
              </Card>
            ))}
          </div>
        )}
      </div>

      <div className="mb-8">
        <div className="flex items-center justify-between mb-1">
          <p className="font-medium text-sm">Simulated rewards</p>
          <Badge tone="saffron">NO REAL VALUE</Badge>
        </div>
        <p className="text-xs text-ink/50 mb-3">
          Claimed rewards give a code restaurant staff can redeem once in staging.
        </p>
        {!rewards ? null : rewards.entitlements.length === 0 ? (
          <p className="text-sm text-ink/50">No simulated rewards issued yet.</p>
        ) : (
          <div className="flex flex-col gap-2">
            {rewards.entitlements.map((ent) => (
              <Card key={ent.id} className="text-sm">
                <div className="flex items-center justify-between gap-2 mb-1">
                  <p className="font-medium">{ent.benefit_name}</p>
                  <Badge tone={ENTITLEMENT_TONE[ent.status] ?? "neutral"}>{ent.status}</Badge>
                </div>
                <p className="text-xs text-ink/50">
                  {ent.restaurant_name} · {ent.tier} · {ent.period} · cost {cents(ent.cost_cents)}
                </p>
                <p className="text-xs text-ink/40">
                  Expires {new Date(ent.expires_at).toLocaleDateString()}
                </p>
                {ent.status === "ISSUED" && (
                  <Button
                    onClick={() => claimReward(ent.id)}
                    disabled={claimingId === ent.id}
                    className="mt-3 w-full"
                    variant="secondary"
                  >
                    {claimingId === ent.id ? "Claiming…" : "Claim simulated reward"}
                  </Button>
                )}
                {ent.status === "CLAIMED" && ent.redemption_code && (
                  <p className="mt-2 font-mono text-sm tracking-wide rounded-lg bg-paper border border-line px-3 py-2 text-center">
                    {ent.redemption_code}
                  </p>
                )}
                <p className="text-[10px] text-ink/40 mt-2">{ent.simulation_label}</p>
              </Card>
            ))}
          </div>
        )}
      </div>

      <p className="font-medium text-sm mb-3">Recent activity</p>
      <div className="flex flex-col gap-2">
        {account.recent_activity.map((txn) => (
          <div key={txn.id} className="flex items-center justify-between text-sm bg-paper-raised border border-line rounded-xl px-4 py-3">
            <div>
              <p>{txn.reason}</p>
              <p className="text-xs text-ink/40">{new Date(txn.created_at).toLocaleDateString()}</p>
            </div>
            <span className={txn.points >= 0 ? "text-success font-medium" : "text-danger font-medium"}>
              {txn.points >= 0 ? "+" : ""}{txn.points}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}
