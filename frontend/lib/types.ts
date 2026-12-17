export type Role = "DINER" | "RESTAURANT" | "ADMIN";

export interface Me {
  id: string;
  full_name: string | null;
  email: string | null;
  phone_number: string | null;
  role: Role;
  created_at: string;
}

export interface Restaurant {
  id: string;
  name: string;
  cuisine: string;
  address: string;
  description: string;
  phone: string;
  email: string;
  opening_hours: string;
  seating_capacity: number;
  image_url: string | null;
  rating: number;
  is_active: boolean;
}

export interface RestaurantApplication {
  id: string;
  name: string;
  cuisine: string;
  address: string;
  description: string;
  phone: string;
  email: string;
  opening_hours: string;
  seating_capacity: number;
  image_url: string | null;
  status: "PENDING" | "APPROVED" | "REJECTED";
  created_at: string;
  reviewed_at: string | null;
}

export interface Offer {
  id: string;
  restaurant_id: string;
  title: string;
  description: string | null;
  discount_percent: number;
  start_date: string;
  end_date: string;
  start_time: string;
  end_time: string;
  max_redemptions: number;
  redemptions_used: number;
  status: "ACTIVE" | "INACTIVE" | "EXPIRED";
  created_at: string;
}

export interface OfferWithRestaurant extends Offer {
  restaurant_name: string;
  restaurant_cuisine: string;
  restaurant_rating: number;
  restaurant_image_url: string | null;
}

export interface Claim {
  id: string;
  offer_id: string;
  diner_id: string;
  redemption_code: string;
  status: "CLAIMED" | "REDEEMED" | "EXPIRED" | "CANCELLED";
  claimed_at: string;
  redeemed_at: string | null;
}

export const SIMULATION_LABEL = "SIMULATED — NO REAL MONEY MOVED";

export interface Transaction {
  id: string;
  claim_id: string;
  offer_id: string;
  diner_id: string;
  restaurant_id: string;
  original_amount_cents: number;
  discount_amount_cents: number;
  final_amount_cents: number;
  platform_commission_cents: number;
  restaurant_payout_cents: number;
  currency: string;
  status: string;
  payment_intent_id?: string | null;
  verified_payment_id?: string | null;
  plan_type?: string | null;
  plan_contract_version?: string | null;
  is_simulated?: boolean;
  simulation_label?: string;
  created_at: string;
}

export interface RewardIssued {
  id: string;
  restaurant_id: string;
  tier: string;
  benefit_key: string;
  period: string;
  cost_cents: number;
  status: string;
  expires_at: string;
  is_simulated: boolean;
  simulation_label: string;
}

export type SimulatedOutcome = "SUCCESS" | "FAILURE" | "UNKNOWN";

export interface CheckoutResponse {
  payment_intent_id: string;
  payment_status: string;
  is_simulated: boolean;
  simulation_label: string;
  replayed: boolean;
  transaction: Transaction | null;
  reward_entitlement: RewardIssued | null;
}

export interface LoyaltyTxn {
  id: string;
  type: "EARNED" | "REDEEMED" | "ADJUSTED";
  points: number;
  reason: string;
  created_at: string;
}

export interface LoyaltyAccount {
  points_balance: number;
  lifetime_points_earned: number;
  credits_available_cents: number;
  recent_activity: LoyaltyTxn[];
  currency?: string;
  is_simulated?: boolean;
  simulation_label?: string;
}

export interface TierProgress {
  achieved: boolean;
  visits: number;
  required_visits: number;
  window_days: number;
  span_days: number;
  min_span_days: number;
}

export interface RestaurantTierProgress {
  restaurant_id: string;
  restaurant_name: string;
  diner_id: string;
  policy_version: string;
  as_of_date: string;
  tier: "NEWCOMER" | "SILVER" | "GOLD" | "PLATINUM";
  qualifying_visits_total: number;
  tiers: Record<"silver" | "gold" | "platinum", TierProgress>;
  is_simulated: boolean;
  simulation_label: string;
}

export interface RewardEntitlement {
  id: string;
  restaurant_id: string;
  restaurant_name: string;
  tier: string;
  benefit_name: string;
  benefit_description: string | null;
  period: string;
  cost_cents: number;
  status: "RESERVED_BUDGET" | "ISSUED" | "CLAIMED" | "REDEEMED" | "EXPIRED" | "CANCELLED";
  expires_at: string;
  claimed_at: string | null;
  redeemed_at: string | null;
  redemption_code: string | null;
  is_simulated: boolean;
  simulation_label: string;
}

export interface DinerRewardsOverview {
  tiers: RestaurantTierProgress[];
  entitlements: RewardEntitlement[];
  is_simulated: boolean;
  simulation_label: string;
}

export interface MerchantRewardSummary {
  budget: {
    approved_budget_cents: number;
    reserved_cents: number;
    consumed_cents: number;
    available_cents: number;
    is_active: boolean;
    currency: string;
  };
  catalog: {
    id: string;
    tier: string;
    name: string;
    description: string | null;
    cost_cents: number;
    stock_total: number;
    stock_remaining: number;
    is_active: boolean;
    is_simulated: boolean;
    simulation_label: string;
  }[];
  counts: {
    issued: number;
    claimed: number;
    redeemed: number;
    expired: number;
    cancelled: number;
    redemptions_recorded: number;
  };
  is_simulated: boolean;
  simulation_label: string;
}

export interface SimulationStatus {
  simulation_enabled: boolean;
  environment: string;
  payment_provider: string;
  real_money_movement: boolean;
  phase_0_status: string;
  simulation_label: string;
  notice: string;
}

export interface Recommendation {
  id: string;
  restaurant_id: string;
  day_of_week: number;
  window_start_hour: number;
  window_end_hour: number;
  historical_occupancy_pct: number;
  available_capacity: number;
  recommended_discount_percent: number;
  estimated_additional_covers: number;
  estimated_incremental_revenue_cents: number;
  rationale: string;
  was_used_for_offer: boolean;
  created_at: string;
}

export interface RestaurantAnalytics {
  today_revenue_cents: number;
  offer_revenue_cents: number;
  redemption_rate_pct: number;
  average_transaction_cents: number;
  estimated_incremental_revenue_cents: number;
  unused_capacity_pct: number;
  best_performing_offer: string | null;
  best_performing_time_window: string | null;
  total_claims: number;
  total_redemptions: number;
}

export interface AdminDashboard {
  restaurants: number;
  pending_applications: number;
  active_offers: number;
  claims: number;
  transactions: number;
  gross_transaction_value_cents: number;
  platform_commission_cents: number;
  active_diners: number;
}

export const DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export function cents(c: number): string {
  return `NPR ${(c / 100).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}
