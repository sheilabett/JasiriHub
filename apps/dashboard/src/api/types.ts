// Shapes returned by the JasiriHub API (apps/api/app/routers/*). Money is always a decimal STRING
// with two places ("2500.00"): it is displayed and sent as text and never used in float arithmetic.

export type Role = "owner" | "staff" | "read_only";
export type ServiceKey =
  | "catalogue"
  | "whatsapp_ai"
  | "orders"
  | "sales_payments"
  | "workflow_automation"
  | "test_automation";
export type Language = "en" | "sw";

export interface ServiceInfo {
  key: ServiceKey;
  label: string;
  description: string;
  available: boolean;
}

export interface Profile {
  user: { id: string; email: string; name: string; mfa_enabled: boolean };
  tenant: { id: string; name: string; slug: string; currency: string; default_language: Language };
  role: Role;
  must_change_password: boolean;
  services: ServiceInfo[];
  /** Where a self-signed-up business stands. Absent only for responses from an older server. */
  subscription?: Subscription;
}

export interface Subscription {
  status: "pending" | "active" | "suspended" | "rejected";
  restriction: "pending" | "trial_expired" | null;
  plan: "standard" | "premium" | null;
  billing_mode: "trial" | "paid" | null;
  payment_reference_on_file: boolean;
  payment_confirmed: boolean;
  trial_ends_at: string | null;
  rejected_reason: string | null;
}

export interface AuthSuccess extends Profile {
  access_token: string;
  refresh_token: string;
  token_type: "Bearer";
  expires_in: number;
}

export interface MfaChallenge {
  mfa_required: true;
  mfa_token: string;
}

export type LoginResult = AuthSuccess | MfaChallenge;

export interface BusinessProfile {
  id: string;
  name: string;
  slug: string;
  currency: string;
  timezone: string;
  default_language: Language;
  contact_phone: string | null;
  contact_email: string | null;
  address: string | null;
  business_hours: string | null;
  reservation_window_hours: number;
}

export type BusinessProfilePatch = Partial<
  Pick<
    BusinessProfile,
    | "name"
    | "default_language"
    | "contact_phone"
    | "contact_email"
    | "address"
    | "business_hours"
    | "reservation_window_hours"
  >
>;

export interface TeamUser {
  id: string;
  email: string;
  name: string;
  role: Role;
  status: "active" | "disabled";
  mfa_enabled: boolean;
  must_change_password: boolean;
  last_login_at: string | null;
}

export interface TeamUserWithTemp extends TeamUser {
  temporary_password: string;
}

export type PaymentType =
  | "mpesa_paybill"
  | "mpesa_till"
  | "mpesa_send_money"
  | "bank_transfer"
  | "cash_on_delivery"
  | "pay_on_pickup"
  | "other";

export interface PaymentMethod {
  id: string;
  type: PaymentType;
  label: string;
  details: Record<string, string>;
  instructions_en: string | null;
  instructions_sw: string | null;
  requires_reference: boolean;
  enabled: boolean;
  sort_order: number;
}

export interface PaymentMethodInput {
  type: PaymentType;
  label: string;
  details: Record<string, string>;
  instructions_en: string | null;
  instructions_sw: string | null;
  requires_reference: boolean;
  enabled: boolean;
  sort_order: number;
}

export type PaymentMethodPatch = Partial<Omit<PaymentMethodInput, "type">>;

export interface Faq {
  id: string;
  language: Language;
  question: string;
  answer: string;
  active: boolean;
}

export type FaqInput = Omit<Faq, "id">;

export interface DeliveryZone {
  id: string;
  name: string;
  fee: string;
  active: boolean;
  notes: string | null;
}

export type DeliveryZoneInput = Omit<DeliveryZone, "id">;

export interface StoreLocation {
  id: string;
  name: string;
  address: string;
  pickup_enabled: boolean;
  hours: string | null;
}

export type StoreLocationInput = Omit<StoreLocation, "id">;

export interface AuditEntry {
  id: string;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  actor_user_id: string | null;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  created_at: string;
}

export interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

export interface Variant {
  id: string;
  product_id: string;
  sku: string | null;
  size: string | null;
  colour: string | null;
  style: string | null;
  price: string;
  active: boolean;
  stock_qty: number;
  reserved_qty: number;
  available_qty: number;
}

export interface VariantInput {
  sku: string | null;
  size: string | null;
  colour: string | null;
  style: string | null;
  price: string;
  initial_stock: number;
  active: boolean;
}

export type VariantPatch = Partial<Omit<VariantInput, "initial_stock">>;

export interface Product {
  id: string;
  name: string;
  description: string | null;
  category: string | null;
  meta_catalogue_item_id: string | null;
  active: boolean;
  created_at: string;
  variants: Variant[];
}

export interface ProductInput {
  name: string;
  description: string | null;
  category: string | null;
  meta_catalogue_item_id: string | null;
  active: boolean;
}

export type ProductPatch = Partial<ProductInput>;

export type StockReason = "restock" | "adjustment" | "return" | "damage";

export interface StockMovement {
  id: string;
  delta: number;
  quantity_after: number;
  reason: string;
  note: string | null;
  actor_user_id: string | null;
  created_at: string;
}

export interface MfaSetup {
  secret: string;
  otpauth_uri: string;
}

// ---- WhatsApp (Phase 3) ----------------------------------------------------------------------
export type ConversationStatus = "bot" | "handover" | "closed";

export interface ConversationCustomer {
  id: string;
  name: string | null;
  phone: string;
  language: Language | null;
  opted_out: boolean;
}

export interface Conversation {
  id: string;
  status: ConversationStatus;
  assigned_user_id: string | null;
  last_message_at: string | null;
  last_customer_message_at: string | null;
  customer: ConversationCustomer;
  preview: string | null;
}

export interface ConversationMessage {
  id: string;
  direction: "in" | "out";
  sender: "customer" | "bot" | "staff";
  type: string;
  body: string | null;
  status: "received" | "queued" | "sent" | "delivered" | "read" | "failed" | "blocked";
  error_code: string | null;
  created_at: string;
}

export interface WhatsAppAccount {
  connected: boolean;
  status?: "active" | "disconnected";
  phone_number_id?: string;
  waba_id?: string | null;
  display_number?: string | null;
  token_hint?: string | null;
  send_mode?: string;
}

export interface WhatsAppAccountInput {
  phone_number_id: string;
  waba_id: string | null;
  display_number: string | null;
  access_token: string;
}
