export type Role = "DINER" | "RESTAURANT" | "STAFF" | "ADMIN";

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
  legal_owner_name?: string | null;
  registration_ref?: string | null;
  branch_name?: string | null;
  settlement_beneficiary?: string | null;
  settlement_account_ref?: string | null;
  timezone?: string;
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
  status: "DRAFT" | "SIMULATED" | "APPROVED" | "SCHEDULED" | "ACTIVE" | "INACTIVE" | "PAUSED" | "EXPIRED" | "ARCHIVED";
  timezone?: string;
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

export interface MerchantVerification {
  id: string;
  application_id: string;
  kind: "IDENTITY" | "BRANCH" | "SETTLEMENT";
  status: "PENDING" | "VERIFIED" | "REJECTED";
  evidence_ref: string | null;
  notes: string | null;
  reviewed_by_admin_id: string | null;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface MenuPriceVersion {
  id: string;
  menu_item_id: string;
  restaurant_id: string;
  version_no: number;
  price_cents: number;
  currency: string;
  effective_from: string;
  effective_to: string | null;
  created_by_user_id: string | null;
  note: string | null;
  created_at: string;
}

export interface MenuCategory {
  id: string;
  restaurant_id: string;
  name: string;
  display_order: number;
  is_active: boolean;
  created_at: string;
}

export interface MenuItem {
  id: string;
  restaurant_id: string;
  category_id: string | null;
  name: string;
  description: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  current_price_cents: number | null;
  current_price_version_id: string | null;
  price_versions: MenuPriceVersion[];
}

export interface MenuOut {
  restaurant_id: string;
  categories: MenuCategory[];
  items: MenuItem[];
}

export interface OfferSchedule {
  id: string;
  offer_id: string;
  offer_version_id: string;
  restaurant_id: string;
  day_of_week: number | null;
  start_time: string;
  end_time: string;
  valid_from: string;
  valid_to: string;
  timezone: string;
  capacity_per_slot: number;
  booking_limit_per_diner: number;
  is_active: boolean;
  created_at: string;
}

export interface OfferVersion {
  id: string;
  offer_id: string;
  restaurant_id: string;
  version_no: number;
  title: string;
  description: string | null;
  discount_percent: number;
  discount_type: string;
  discount_cap_cents: number | null;
  min_purchase_cents: number;
  baseline_price_source: string | null;
  eligible_item_ids: string[];
  stacking_policy: string;
  timezone: string;
  approval_status: "DRAFT" | "PENDING_APPROVAL" | "APPROVED" | "REJECTED";
  content_hash: string | null;
  created_by_user_id: string | null;
  approved_by_user_id: string | null;
  approved_at: string | null;
  created_at: string;
  schedules: OfferSchedule[];
}

export interface QuoteItemSnapshot {
  menu_item_id: string;
  name: string;
  quantity: number;
  unit_price_cents: number;
  price_version_id: string;
  price_version_no: number;
  currency: string;
  line_total_cents: number;
}

export interface Quote {
  id: string;
  quote_ref: string;
  offer_id: string;
  offer_version_id: string;
  restaurant_id: string;
  schedule_id: string;
  diner_id: string;
  slot_date: string;
  subtotal_cents: number;
  discount_amount_cents: number;
  total_cents: number;
  currency: string;
  baseline_snapshot: {
    items: QuoteItemSnapshot[];
    subtotal_cents: number;
    eligible_subtotal_cents: number;
  };
  offer_snapshot: Record<string, unknown>;
  quote_hash: string;
  quote_signature: string;
  status: "ACTIVE" | "BOOKED" | "EXPIRED" | "CANCELLED";
  expires_at: string;
  created_at: string;
  booked_at: string | null;
}

export interface Booking {
  id: string;
  booking_ref: string;
  booking_code: string;
  quote_id: string;
  offer_id: string;
  offer_version_id: string;
  restaurant_id: string;
  schedule_id: string;
  diner_id: string;
  slot_date: string;
  slot_start_at: string;
  slot_end_at: string;
  subtotal_cents: number;
  discount_amount_cents: number;
  total_cents: number;
  currency: string;
  status: "BOOKED" | "VALIDATED" | "EXPIRED" | "CANCELLED";
  idempotency_key: string | null;
  valid_until: string;
  validated_at: string | null;
  validated_by_user_id: string | null;
  created_at: string;
  replayed?: boolean;
}

export interface StaffMember {
  id: string;
  user_id: string;
  restaurant_id: string;
  email: string | null;
  full_name: string | null;
  role: "MANAGER" | "CASHIER";
  is_active: boolean;
  created_at: string;
}

export interface StaffContext {
  user_id: string;
  role: "STAFF" | "MERCHANT_OWNER";
  staff_role: "MANAGER" | "CASHIER" | null;
  restaurant_id: string;
  restaurant_name: string | null;
  permissions: string[];
}

export interface AuditEvent {
  id: string;
  actor_user_id: string | null;
  actor_role: string;
  restaurant_id: string | null;
  action: string;
  target_type: string;
  target_id: string;
  metadata_json: string;
  created_at: string;
}

// ---------------------------------------------------------------------------
// Phase 2 F01-F03: trust, fraud/risk and disputes
// ---------------------------------------------------------------------------
export type RiskSeverity = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
export type RiskSignalStatus = "OPEN" | "REVIEWED" | "DISMISSED" | "ESCALATED" | "CASE_LINKED";
export type RiskHoldStatus = "ACTIVE" | "RELEASED";
export type RiskHoldScope = "REWARD_EARNING" | "REWARD_REDEMPTION" | "PAYMENT_SETTLEMENT" | "OFFER_PUBLISHING";
export type RiskCaseStatus =
  | "OPEN" | "TRIAGE" | "EVIDENCE_COLLECTION" | "MERCHANT_RESPONSE" | "DECISION"
  | "ACTION" | "NO_ACTION" | "APPEAL" | "FINAL_REVIEW" | "CLOSED";
export type RiskCaseType = "COMPLAINT" | "FRAUD_INVESTIGATION";
export type ComplaintCategory = "BYPASS" | "UNHONOURED_OFFER" | "PAYMENT" | "REWARD" | "BOOKING" | "OTHER";
export type RiskEvidenceKind =
  | "NOTE" | "RECEIPT" | "SCREENSHOT" | "LINK" | "SYSTEM_RECORD"
  | "MERCHANT_STATEMENT" | "CUSTOMER_STATEMENT" | "ADMIN_NOTE";
export type AppealStatus = "PENDING" | "UNDER_REVIEW" | "ACCEPTED" | "REJECTED";

export interface ThreatRegisterEntry {
  threat_type: string;
  title: string;
  prevention: string;
  detection: string;
  enforcement: string;
  rule_codes: string[];
}

export interface ThreatRegister {
  version: string;
  note: string;
  threats: ThreatRegisterEntry[];
}

export interface RiskRuleVersion {
  id: string;
  rule_code: string;
  version: string;
  name: string;
  description: string;
  threat_type: string;
  deterministic_guard: boolean;
  default_severity: RiskSeverity;
  score: number;
  config: Record<string, unknown>;
  is_active: boolean;
  effective_from: string;
  created_by_user_id: string | null;
  created_at: string;
}

export interface RiskSignal {
  id: string;
  signal_ref: string;
  rule_code: string;
  rule_version: string;
  rule_version_id: string | null;
  threat_type: string;
  severity: RiskSeverity;
  score: number;
  status: RiskSignalStatus;
  deterministic_guard: boolean;
  restaurant_id: string | null;
  diner_id: string | null;
  actor_user_id: string | null;
  source_type: string;
  source_id: string | null;
  evidence: Record<string, unknown>;
  provenance: Record<string, unknown>;
  detected_at: string;
  created_at: string;
  reviewed_by_user_id: string | null;
  reviewed_at: string | null;
  review_notes: string | null;
}

export interface RiskDecision {
  id: string;
  decision_ref: string;
  subject_type: string;
  subject_id: string;
  restaurant_id: string | null;
  diner_id: string | null;
  risk_score: number;
  signal_ids: string[];
  rule_versions: string[];
  recommendation: string;
  applied_action: string;
  rationale: string;
  is_advisory: boolean;
  requires_human_review: boolean;
  decided_by_user_id: string | null;
  created_at: string;
}

export interface RiskHold {
  id: string;
  hold_ref: string;
  case_id: string | null;
  signal_id: string | null;
  scope: RiskHoldScope;
  target_type: "DINER" | "RESTAURANT";
  target_id: string;
  restaurant_id: string | null;
  reason: string;
  status: RiskHoldStatus;
  is_reversible: boolean;
  expires_at: string | null;
  created_by_user_id: string | null;
  released_by_user_id: string | null;
  released_at: string | null;
  release_reason: string | null;
  created_at: string;
}

export interface IntegrityScanResult {
  scanned_at: string;
  checked: Record<string, number>;
  signals_created: number;
  signal_ids: string[];
  is_advisory_except_reversible_guards: boolean;
  note: string;
  signals: RiskSignal[];
}

export interface CaseComplaint {
  id: string;
  category: ComplaintCategory;
  description: string;
  booking_id: string | null;
  claim_id: string | null;
  transaction_id: string | null;
  offer_id: string | null;
  reward_entitlement_id: string | null;
  status: string;
}

export interface CaseSummary {
  id: string;
  case_ref: string;
  case_type: RiskCaseType;
  status: RiskCaseStatus;
  restaurant_id: string | null;
  restaurant_name: string | null;
  complainant_user_id: string | null;
  subject_diner_id: string | null;
  summary: string;
  priority: string;
  assigned_admin_id: string | null;
  related_type: string | null;
  related_id: string | null;
  resolution_outcome: string | null;
  resolution_notes: string | null;
  decided_by_user_id: string | null;
  decided_at: string | null;
  closed_at: string | null;
  created_by_user_id: string | null;
  created_at: string;
  updated_at: string;
  version: number;
  complaint: CaseComplaint | null;
}

export interface CaseEvidence {
  id: string;
  case_id: string;
  submitted_by_user_id: string | null;
  submitted_role: string;
  evidence_type: RiskEvidenceKind;
  title: string | null;
  content_text: string;
  reference_ref: string | null;
  content_hash: string;
  previous_hash: string | null;
  chain_hash: string;
  visibility: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface CaseEvidenceChain {
  case_id?: string;
  valid: boolean;
  evidence_count: number;
  broken_at_evidence_id: string | null;
}

export interface CaseAction {
  id: string;
  case_id: string;
  actor_user_id: string | null;
  actor_role: string;
  action: string;
  from_status: string | null;
  to_status: string | null;
  notes: string | null;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface CaseAppeal {
  id: string;
  case_id: string;
  appellant_user_id: string;
  appellant_party: string;
  reason: string;
  status: AppealStatus;
  decision_notes: string | null;
  decided_by_user_id: string | null;
  decided_at: string | null;
  created_at: string;
}

export interface CaseNotification {
  id: string;
  case_id: string;
  recipient_user_id: string;
  recipient_role: string;
  channel: string;
  event_type: string;
  title: string;
  body: string;
  delivery_status: string;
  created_at: string;
  read_at: string | null;
}

export interface CaseDetail extends CaseSummary {
  evidence: CaseEvidence[];
  evidence_chain: CaseEvidenceChain;
  actions: CaseAction[];
  appeals: CaseAppeal[];
  holds: RiskHold[];
  notifications: CaseNotification[];
  signals?: RiskSignal[];
}

export const DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export function cents(c: number): string {
  return `NPR ${(c / 100).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}
