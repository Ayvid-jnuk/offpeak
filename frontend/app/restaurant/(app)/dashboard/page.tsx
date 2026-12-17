"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type {
  Claim, MerchantRewardSummary, Recommendation, RestaurantAnalytics,
} from "@/lib/types";
import { DAY_NAMES, cents } from "@/lib/types";
import { Badge, Button, Card, ErrorBanner, Input, StatCard } from "@/components/ui";

interface RewardRedeemResult {
  id: string;
  status: string;
  redeemed_at: string | null;
  redemption_code: string | null;
  cost_cents: number;
  is_simulated: boolean;
  simulation_label: string;
}

export default function RestaurantDashboard() {
  const [rec, setRec] = useState<Recommendation | null>(null);
  const [analytics, setAnalytics] = useState<RestaurantAnalytics | null>(null);
  const [loadingRec, setLoadingRec] = useState(false);
  const [creatingOffer, setCreatingOffer] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [offerCreated, setOfferCreated] = useState(false);

  const [redemptionCode, setRedemptionCode] = useState("");
  const [redeemResult, setRedeemResult] = useState<Claim | null>(null);
  const [redeemError, setRedeemError] = useState<string | null>(null);

  const [rewardSummary, setRewardSummary] = useState<MerchantRewardSummary | null>(null);
  const [rewardError, setRewardError] = useState<string | null>(null);
  const [budgetInput, setBudgetInput] = useState("");
  const [savingBudget, setSavingBudget] = useState(false);
  const [togglingItemId, setTogglingItemId] = useState<string | null>(null);
  const [rewardCode, setRewardCode] = useState("");
  const [rewardRedeemResult, setRewardRedeemResult] = useState<RewardRedeemResult | null>(null);
  const [rewardRedeeming, setRewardRedeeming] = useState(false);

  function loadAnalytics() {
    api.get<RestaurantAnalytics>("/restaurants/me/analytics").then(setAnalytics).catch(() => null);
  }

  const loadRewardSummary = useCallback(() => {
    api.get<MerchantRewardSummary>("/restaurants/me/rewards")
      .then((summary) => {
        setRewardSummary(summary);
        setBudgetInput((summary.budget.approved_budget_cents / 100).toFixed(2));
      })
      .catch(() => setRewardError("Couldn't load simulated reward program"));
  }, []);

  useEffect(() => {
    api.get<Recommendation | null>("/restaurants/me/recommendations/latest").then(setRec).catch(() => null);
    loadAnalytics();
    loadRewardSummary();
  }, [loadRewardSummary]);

  async function generateRecommendation() {
    setError(null);
    setLoadingRec(true);
    try {
      const r = await api.post<Recommendation>("/restaurants/me/recommendations/generate");
      setRec(r);
      setOfferCreated(false);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Not enough historical data yet");
    } finally {
      setLoadingRec(false);
    }
  }

  async function createOfferFromRec() {
    if (!rec) return;
    setError(null);
    setCreatingOffer(true);
    try {
      await api.post(`/restaurants/me/recommendations/${rec.id}/create-offer`, {
        recommendation_id: rec.id,
        max_redemptions: 20,
      });
      setOfferCreated(true);
      loadAnalytics();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't create offer");
    } finally {
      setCreatingOffer(false);
    }
  }

  async function redeem() {
    setRedeemError(null);
    setRedeemResult(null);
    try {
      const claim = await api.post<Claim>("/claims/redeem", { redemption_code: redemptionCode });
      setRedeemResult(claim);
      setRedemptionCode("");
      loadAnalytics();
    } catch (e) {
      setRedeemError(e instanceof ApiError ? e.message : "Couldn't redeem this code");
    }
  }

  async function saveBudget() {
    setRewardError(null);
    const parsed = Number.parseFloat(budgetInput);
    if (!Number.isFinite(parsed) || parsed < 0) {
      setRewardError("Enter a valid simulated reward budget in NPR");
      return;
    }
    setSavingBudget(true);
    try {
      const summary = await api.put<MerchantRewardSummary>("/restaurants/me/rewards/budget", {
        approved_budget_cents: Math.round(parsed * 100),
      });
      setRewardSummary(summary);
      setBudgetInput((summary.budget.approved_budget_cents / 100).toFixed(2));
    } catch (e) {
      setRewardError(e instanceof ApiError ? e.message : "Couldn't update simulated budget");
    } finally {
      setSavingBudget(false);
    }
  }

  async function toggleCatalogItem(itemId: string, isActive: boolean) {
    setRewardError(null);
    setTogglingItemId(itemId);
    try {
      await api.patch(`/restaurants/me/rewards/catalog/${itemId}`, { is_active: isActive });
      loadRewardSummary();
    } catch (e) {
      setRewardError(e instanceof ApiError ? e.message : "Couldn't update simulated reward item");
    } finally {
      setTogglingItemId(null);
    }
  }

  async function redeemReward() {
    setRewardError(null);
    setRewardRedeemResult(null);
    setRewardRedeeming(true);
    try {
      const result = await api.post<RewardRedeemResult>("/loyalty/rewards/redeem", {
        redemption_code: rewardCode.trim().toUpperCase(),
      });
      setRewardRedeemResult(result);
      setRewardCode("");
      loadRewardSummary();
    } catch (e) {
      setRewardError(e instanceof ApiError ? e.message : "Couldn't redeem this simulated reward");
    } finally {
      setRewardRedeeming(false);
    }
  }

  return (
    <div className="flex flex-col gap-8">
      <div>
        <h1 className="font-display text-3xl mb-1">Dashboard</h1>
        <p className="text-ink/60 text-sm">A quick read on today, and where your next off-peak window is.</p>
      </div>

      {analytics && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <StatCard label="Today's revenue" value={cents(analytics.today_revenue_cents)} />
          <StatCard label="Redemption rate" value={`${analytics.redemption_rate_pct}%`} />
          <StatCard label="Unused capacity" value={`${analytics.unused_capacity_pct}%`} />
          <StatCard label="Total claims" value={String(analytics.total_claims)} />
        </div>
      )}

      <Card className="border-saffron/40">
        <div className="flex items-center justify-between mb-4">
          <p className="font-display text-xl">Today&apos;s Opportunity</p>
          <button onClick={generateRecommendation} disabled={loadingRec} className="text-xs text-teal underline">
            {loadingRec ? "Analyzing…" : "Re-run analysis"}
          </button>
        </div>

        {error && <div className="mb-4"><ErrorBanner message={error} /></div>}

        {!rec && !error && (
          <p className="text-sm text-ink/60">
            No recommendation yet. Click &quot;Re-run analysis&quot; to scan your historical occupancy data.
          </p>
        )}

        {rec && rec.recommended_discount_percent === 0 && (
          <p className="text-sm text-ink/70">{rec.rationale}</p>
        )}

        {rec && rec.recommended_discount_percent > 0 && (
          <div className="grid md:grid-cols-2 gap-6">
            <div>
              <p className="text-sm text-ink/50 mb-1">Quiet window detected</p>
              <p className="font-display text-2xl mb-1">
                {DAY_NAMES[rec.day_of_week]} {rec.window_start_hour}:00–{rec.window_end_hour}:00
              </p>
              <p className="text-sm text-ink/60">{rec.rationale}</p>
            </div>
            <div className="grid grid-cols-2 gap-3 content-start">
              <div>
                <p className="text-xs text-ink/50">Historical occupancy</p>
                <p className="font-display text-xl">{rec.historical_occupancy_pct}%</p>
              </div>
              <div>
                <p className="text-xs text-ink/50">Available capacity</p>
                <p className="font-display text-xl">{rec.available_capacity} seats</p>
              </div>
              <div>
                <p className="text-xs text-ink/50">Recommended discount</p>
                <p className="font-display text-xl text-saffron-deep">{rec.recommended_discount_percent}%</p>
              </div>
              <div>
                <p className="text-xs text-ink/50">Est. incremental revenue</p>
                <p className="font-display text-xl">+{cents(rec.estimated_incremental_revenue_cents)}</p>
              </div>
            </div>
          </div>
        )}

        {rec && rec.recommended_discount_percent > 0 && (
          <div className="mt-5">
            {offerCreated || rec.was_used_for_offer ? (
              <p className="text-sm text-success font-medium">Offer created from this recommendation.</p>
            ) : (
              <Button onClick={createOfferFromRec} disabled={creatingOffer} variant="secondary">
                {creatingOffer ? "Creating…" : "Create recommended offer"}
              </Button>
            )}
          </div>
        )}
      </Card>

      <Card>
        <p className="font-display text-xl mb-4">Redeem a claim</p>
        <div className="flex gap-3 items-end mb-3">
          <Input
            label="Redemption code"
            placeholder="OFFPEAK-XXXXXX"
            value={redemptionCode}
            onChange={(e) => setRedemptionCode(e.target.value.toUpperCase())}
            className="font-mono"
          />
          <Button onClick={redeem} disabled={!redemptionCode}>Redeem</Button>
        </div>
        {redeemError && <ErrorBanner message={redeemError} />}
        {redeemResult && (
          <p className="text-sm text-success">
            Redeemed! The diner can now complete simulated checkout in their app.
          </p>
        )}
      </Card>

      <Card className="border-saffron/50">
        <div className="flex items-center justify-between mb-1">
          <p className="font-display text-xl">Simulated reward program</p>
          <Badge tone="saffron">STAGING SIMULATION</Badge>
        </div>
        <p className="text-xs text-ink/50 mb-4">
          Merchant-funded budget and catalog for staging rewards. No real money,
          payouts or reward value move.
        </p>

        {rewardError && <div className="mb-4"><ErrorBanner message={rewardError} /></div>}

        {!rewardSummary ? (
          <p className="text-sm text-ink/50">Loading simulated reward program…</p>
        ) : (
          <div className="flex flex-col gap-5">
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              <div>
                <p className="text-xs text-ink/50">Approved budget</p>
                <p className="font-display text-xl">{cents(rewardSummary.budget.approved_budget_cents)}</p>
              </div>
              <div>
                <p className="text-xs text-ink/50">Reserved</p>
                <p className="font-display text-xl">{cents(rewardSummary.budget.reserved_cents)}</p>
              </div>
              <div>
                <p className="text-xs text-ink/50">Consumed</p>
                <p className="font-display text-xl">{cents(rewardSummary.budget.consumed_cents)}</p>
              </div>
              <div>
                <p className="text-xs text-ink/50">Available</p>
                <p className="font-display text-xl">{cents(rewardSummary.budget.available_cents)}</p>
              </div>
            </div>
            <p className="text-xs text-ink/50">
              Issued {rewardSummary.counts.issued} · Claimed {rewardSummary.counts.claimed} ·
              Redeemed {rewardSummary.counts.redeemed} · Expired {rewardSummary.counts.expired} ·
              Cancelled {rewardSummary.counts.cancelled}
            </p>

            <div className="flex gap-3 items-end">
              <Input
                label="Approved reward budget (NPR, simulated)"
                type="number"
                step="0.01"
                value={budgetInput}
                onChange={(e) => setBudgetInput(e.target.value)}
              />
              <Button onClick={saveBudget} disabled={savingBudget} variant="secondary">
                {savingBudget ? "Saving…" : "Update budget"}
              </Button>
            </div>

            <div>
              <p className="font-medium text-sm mb-2">Reward catalog</p>
              <div className="flex flex-col gap-2">
                {rewardSummary.catalog.map((item) => (
                  <div
                    key={item.id}
                    className="flex items-center justify-between gap-3 rounded-xl border border-line px-3 py-2 text-sm"
                  >
                    <div>
                      <p className="font-medium">
                        <span className="uppercase text-xs text-ink/50 mr-2">{item.tier}</span>
                        {item.name}
                      </p>
                      <p className="text-xs text-ink/50">
                        Cost {cents(item.cost_cents)} · stock{" "}
                        {item.stock_total === 0 ? "unlimited (staging)" : `${item.stock_remaining}/${item.stock_total}`}
                      </p>
                    </div>
                    <Button
                      variant="ghost"
                      onClick={() => toggleCatalogItem(item.id, !item.is_active)}
                      disabled={togglingItemId === item.id}
                    >
                      {togglingItemId === item.id
                        ? "Saving…"
                        : item.is_active ? "Pause future earning" : "Resume"}
                    </Button>
                  </div>
                ))}
              </div>
            </div>

            <div className="border-t border-line pt-4">
              <p className="font-medium text-sm mb-2">Redeem a simulated reward</p>
              <div className="flex gap-3 items-end mb-3">
                <Input
                  label="Reward code"
                  placeholder="SIMREWARD-XXXXXXXX"
                  value={rewardCode}
                  onChange={(e) => setRewardCode(e.target.value.toUpperCase())}
                  className="font-mono"
                />
                <Button onClick={redeemReward} disabled={!rewardCode || rewardRedeeming}>
                  {rewardRedeeming ? "Redeeming…" : "Redeem reward"}
                </Button>
              </div>
              {rewardRedeemResult && (
                <p className="text-sm text-success">
                  SIMULATED reward redeemed once ({rewardRedeemResult.status}) — no real
                  value was provided. {rewardRedeemResult.simulation_label}
                </p>
              )}
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}
