import type { ApiClient } from "./client";
import type {
  AuditEntry,
  Conversation,
  ConversationMessage,
  ConversationStatus,
  AuthSuccess,
  BusinessProfile,
  BusinessProfilePatch,
  DeliveryZone,
  DeliveryZoneInput,
  Faq,
  FaqInput,
  Language,
  LoginResult,
  MfaSetup,
  Page,
  PaymentMethod,
  PaymentMethodInput,
  PaymentMethodPatch,
  Product,
  ProductInput,
  ProductPatch,
  Profile,
  Role,
  StockMovement,
  StockReason,
  StoreLocation,
  StoreLocationInput,
  TeamUser,
  TeamUserWithTemp,
  Variant,
  VariantInput,
  VariantPatch,
  WhatsAppAccount,
  Subscription,
  WhatsAppAccountInput,
} from "./types";

const v1 = "/api/v1";

/** One typed function per API call. Request bodies are passed through exactly as given (money stays a string). */
export function createApi(client: ApiClient) {
  const get = <T>(path: string, query?: Record<string, string | number | boolean | null | undefined>) =>
    client.request<T>("GET", v1 + path, { query });
  const post = <T>(path: string, body?: unknown, auth = true) => client.request<T>("POST", v1 + path, { body, auth });
  const patch = <T>(path: string, body: unknown) => client.request<T>("PATCH", v1 + path, { body });
  const put = <T>(path: string, body: unknown) => client.request<T>("PUT", v1 + path, { body });
  const del = (path: string) => client.request<void>("DELETE", v1 + path);

  return {
    auth: {
      login: (email: string, password: string) => post<LoginResult>("/auth/login", { email, password }, false),
      verifyMfa: (mfaToken: string, code: string) =>
        post<AuthSuccess>("/auth/mfa/verify", { mfa_token: mfaToken, code }, false),
      me: () => get<Profile>("/auth/me"),
      changePassword: (currentPassword: string, newPassword: string) =>
        post<AuthSuccess>("/auth/change-password", { current_password: currentPassword, new_password: newPassword }),
      mfaSetup: () => post<MfaSetup>("/auth/mfa/setup"),
      mfaEnable: (code: string) => post<{ mfa_enabled: boolean }>("/auth/mfa/enable", { code }),
      mfaDisable: (password: string, code: string) =>
        post<{ mfa_enabled: boolean }>("/auth/mfa/disable", { password, code }),
    },
    business: {
      profile: () => get<BusinessProfile>("/business/profile"),
      setPaymentReference: (paymentReference: string) =>
        put<Subscription>("/business/subscription/payment-reference", { payment_reference: paymentReference }),
      updateProfile: (body: BusinessProfilePatch) => patch<BusinessProfile>("/business/profile", body),
      users: () => get<TeamUser[]>("/business/users"),
      createUser: (body: { email: string; name: string; role: Exclude<Role, "owner"> }) =>
        post<TeamUserWithTemp>("/business/users", body),
      updateUser: (id: string, body: { name?: string; role?: Exclude<Role, "owner">; status?: "active" | "disabled" }) =>
        patch<TeamUser>(`/business/users/${id}`, body),
      resetPassword: (id: string) => post<TeamUserWithTemp>(`/business/users/${id}/reset-password`),
      resetMfa: (id: string) => post<TeamUser>(`/business/users/${id}/reset-mfa`),
      paymentMethods: () => get<PaymentMethod[]>("/business/payment-methods"),
      createPaymentMethod: (body: PaymentMethodInput) => post<PaymentMethod>("/business/payment-methods", body),
      updatePaymentMethod: (id: string, body: PaymentMethodPatch) =>
        patch<PaymentMethod>(`/business/payment-methods/${id}`, body),
      faqs: (language?: Language) => get<Faq[]>("/business/faqs", { language }),
      createFaq: (body: FaqInput) => post<Faq>("/business/faqs", body),
      updateFaq: (id: string, body: Partial<FaqInput>) => patch<Faq>(`/business/faqs/${id}`, body),
      deleteFaq: (id: string) => del(`/business/faqs/${id}`),
      zones: () => get<DeliveryZone[]>("/business/delivery-zones"),
      createZone: (body: DeliveryZoneInput) => post<DeliveryZone>("/business/delivery-zones", body),
      updateZone: (id: string, body: Partial<DeliveryZoneInput>) =>
        patch<DeliveryZone>(`/business/delivery-zones/${id}`, body),
      locations: () => get<StoreLocation[]>("/business/locations"),
      createLocation: (body: StoreLocationInput) => post<StoreLocation>("/business/locations", body),
      updateLocation: (id: string, body: Partial<StoreLocationInput>) =>
        patch<StoreLocation>(`/business/locations/${id}`, body),
      auditLogs: (query: { limit?: number; cursor?: string | null; action?: string }) =>
        get<Page<AuditEntry>>("/business/audit-logs", query),
    },
    whatsapp: {
      account: () => get<WhatsAppAccount>("/business/whatsapp-account"),
      connect: (body: WhatsAppAccountInput) => client.request<WhatsAppAccount>("PUT", v1 + "/business/whatsapp-account", { body }),
      disconnect: () => del("/business/whatsapp-account"),
      conversations: (query: { status?: ConversationStatus; limit?: number; cursor?: string | null }) =>
        get<Page<Conversation>>("/conversations", query),
      conversation: (id: string) => get<Conversation>(`/conversations/${id}`),
      messages: (id: string, query: { limit?: number; cursor?: string | null }) =>
        get<Page<ConversationMessage>>(`/conversations/${id}/messages`, query),
      takeOver: (id: string) => post<Conversation>(`/conversations/${id}/handover`),
      release: (id: string) => post<Conversation>(`/conversations/${id}/handover/release`),
      reply: (id: string, body: string) => post<{ id: string; status: string }>(`/conversations/${id}/messages`, { body }),
    },
    catalogue: {
      products: (query: { q?: string; category?: string; active?: boolean; limit?: number; cursor?: string | null }) =>
        get<Page<Product>>("/products", query),
      product: (id: string) => get<Product>(`/products/${id}`),
      createProduct: (body: ProductInput) => post<Product>("/products", body),
      updateProduct: (id: string, body: ProductPatch) => patch<Product>(`/products/${id}`, body),
      deactivateProduct: (id: string) => del(`/products/${id}`),
      createVariant: (productId: string, body: VariantInput) => post<Variant>(`/products/${productId}/variants`, body),
      updateVariant: (productId: string, variantId: string, body: VariantPatch) =>
        patch<Variant>(`/products/${productId}/variants/${variantId}`, body),
      adjustStock: (
        productId: string,
        variantId: string,
        body: { delta: number; reason: StockReason; note: string | null },
      ) => post<Variant>(`/products/${productId}/variants/${variantId}/stock-adjustments`, body),
      movements: (productId: string, variantId: string, query: { limit?: number; cursor?: string | null }) =>
        get<Page<StockMovement>>(`/products/${productId}/variants/${variantId}/stock-movements`, query),
    },
  };
}

export type Api = ReturnType<typeof createApi>;
