const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8080/api/v1';

export interface PublicBusinessInformation {
  legalName: string; address: string; customerCareEmail: string; customerCarePhone: string;
  grievanceOfficerName: string; grievanceOfficerDesignation: string; grievanceEmail: string; grievancePhone: string;
  terms: string; privacy: string; returns: string;
}

export interface TaxPreview {
  kind: 'simulation_only'; sellerStateCode: string; placeOfSupplyStateCode: string; taxTreatment: 'cgst_sgst' | 'cgst_utgst' | 'igst';
  lines: { productId: string; quantity: number; hsn: string; unitCode: string; taxablePaise: number; rateBps: number; taxPaise: number; totalPaise: number }[];
  freight: { taxablePaise: number; rateBps: number; taxPaise: number; totalPaise: number };
  totals: { taxablePaise: number; cgstPaise: number; sgstPaise: number; utgstPaise: number; igstPaise: number; taxPaise: number; totalPaise: number };
  limitations: string[];
}

export interface TestCreditEligibility {
  refundId: string; orderId: string; refundPaise: number; freightTaxableAvailablePaise: number;
  items: { productId: string; title: string; orderedQuantity: number; availableQuantity: number }[];
  existing: { kind: string; totals: { totalPaise: number } } | null;
}

export interface StockMovementRecord {
  id: string; kind: string; unit: string; beforeQty: number | null; afterQty: number | null;
  deltaQty: number | null; reason: string | null; orderId: string | null; actorRole: string | null; createdAt: string; merchantName: string | null;
}

export interface PromotionHistoryRecord {
  dealId: string; dealRate: string; minQuantity: number; status: string;
  expiresAt: string | null; observation: string; observedAt: string;
}

export interface PromotionTerms {
  productId: string;
  dealRate: number;
  minQuantity: number;
  expiresAt: string;
}

export interface Promotion {
  id: string;
  productId: string | null;
  material: string;
  brand: string;
  unit: string;
  originalRate: number;
  dealRate: number;
  discountPct: number;
  minOrder: string;
  minQuantity: number | null;
  expiresAt: string | null;
  status: 'pending' | 'approved' | 'rejected';
  active: boolean;
}

interface PromotionSku {
  id: string;
  title: string;
  price: number;
  unit: string;
  moq: number;
  merchantName: string;
}

export interface ApiResponse<T> {
  success: boolean;
  message: string;
  data: T;
  error: any;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
    this.name = 'ApiError';
  }
}

class ApiClient {
  private baseUrl: string;
  private token: string | null = null;
  private isAuthenticating: boolean = false;

  constructor(baseUrl: string = API_BASE_URL) {
    this.baseUrl = baseUrl;
    if (typeof window !== 'undefined') {
      this.token = localStorage.getItem('admin_access_token');
    }
  }

  setToken(token: string | null) {
    this.token = token;
    if (typeof window !== 'undefined') {
      if (token) {
        localStorage.setItem('admin_access_token', token);
      } else {
        localStorage.removeItem('admin_access_token');
      }
    }
  }

  getToken(): string | null {
    if (typeof window !== 'undefined' && !this.token) {
      this.token = localStorage.getItem('admin_access_token');
    }
    return this.token;
  }

  async signOut(): Promise<void> {
    const token = this.getToken();
    this.setToken(null);
    if (!token) return;
    try {
      await fetch(`${this.baseUrl}/auth/logout`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
      });
    } catch {
      return;
    }
  }

  private async request<T>(
    endpoint: string,
    options: RequestInit = {},
    isRetry: boolean = false
  ): Promise<T> {
    const token = this.getToken();


    const url = `${this.baseUrl}${endpoint}`;
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      ...(options.headers as Record<string, string>),
    };

    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }

    try {
      const response = await fetch(url, {
        ...options,
        headers,
      });

      const data: any = await response.json().catch(() => ({}));

      if (!response.ok) {
        if ((response.status === 401 || response.status === 403) && !isRetry && !endpoint.includes('/auth/login')) {
          this.setToken(null);
        }

        const errorMsg = data?.detail || data?.message || 'Request failed';
        throw new ApiError(
          response.status,
          typeof errorMsg === 'string' ? errorMsg : JSON.stringify(errorMsg)
        );
      }

      return data.data !== undefined ? data.data : data;
    } catch (error) {
      if (error instanceof ApiError) {
        throw error;
      }
      throw new Error('Network error or unable to reach server');
    }
  }

  async get<T>(endpoint: string): Promise<T> {
    return this.request<T>(endpoint, { method: 'GET' });
  }

  async post<T>(endpoint: string, body?: any, headers?: Record<string, string>): Promise<T> {
    return this.request<T>(endpoint, {
      method: 'POST',
      body: body !== undefined ? JSON.stringify(body) : undefined,
      headers,
    });
  }

  async put<T>(endpoint: string, body?: any): Promise<T> {
    return this.request<T>(endpoint, {
      method: 'PUT',
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  }

  async delete<T>(endpoint: string): Promise<T> {
    return this.request<T>(endpoint, { method: 'DELETE' });
  }

  async upload(file: File): Promise<{ url: string; filename: string }> {
    const token = this.getToken();
    const formData = new FormData();
    formData.append('file', file);
    const headers: Record<string, string> = {};
    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }
    const res = await fetch(`${this.baseUrl}/upload`, {
      method: 'POST',
      headers,
      body: formData,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new ApiError(res.status, data?.message || 'File upload failed');
    }
    return data.data;
  }
}

export const apiClient = new ApiClient();

export async function downloadOnboardingProof(
  collection: 'merchants' | 'verifications', id: string, kind: string
): Promise<void> {
  const token = apiClient.getToken();
  if (!token) throw new ApiError(401, 'Sign in to download this document.');
  const path = `/admin/${collection}/${encodeURIComponent(id)}/proofs/${encodeURIComponent(kind)}`;
  const response = await fetch(`${API_BASE_URL}${path}`, { headers: { Authorization: `Bearer ${token}` } });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new ApiError(response.status, data?.detail || data?.message || 'Could not download the document.');
  }

  const blob = await response.blob();
  const extensions: Record<string, string> = {
    'application/pdf': 'pdf', 'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp',
  };
  const extension = extensions[blob.type];
  if (!extension) throw new Error('The server returned an unsupported document format.');
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = `${kind}.${extension}`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const authApi = {
  login: (phoneOrEmail: string, password: string) =>
    apiClient.post('/auth/login', { phone_or_email: phoneOrEmail, password }),

  register: (data: { name: string; email: string; phone: string; password: string; role: string }) =>
    apiClient.post('/auth/register', data),

  getProfile: () => apiClient.get('/auth/me'),
};

export const adminApi = {
  getStockHistory: (id: string) => apiClient.get<{ productId: string; records: StockMovementRecord[] }>(`/admin/products/${encodeURIComponent(id)}/stock-history`),
  getPromotionHistory: (id: string) => apiClient.get<{ records: PromotionHistoryRecord[] }>(`/admin/products/${encodeURIComponent(id)}/promotion-history`),
  getTestCredit: (refundId: string) => apiClient.get<TestCreditEligibility>(`/admin/test-credit-allocations/${encodeURIComponent(refundId)}`),
  saveTestCredit: (data: { refundId: string; items: { productId: string; quantity: number }[]; freightTaxablePaise: number }) =>
    apiClient.post<{ kind: string; totals: { totalPaise: number } }>('/admin/test-credit-allocations', data),
  downloadTestCredit: async (refundId: string) => {
    const token = apiClient.getToken();
    if (!token) throw new ApiError(401, 'Sign in to download the test preview.');
    const response = await fetch(`${API_BASE_URL}/admin/test-credit-allocations/${encodeURIComponent(refundId)}/preview`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new ApiError(response.status, data?.detail || 'Unable to download the test preview.');
    }
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement('a');
    link.href = url;
    link.download = 'test-credit-allocation.html';
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
  previewTax: (data: { items: { productId: string; quantity: number }[]; placeOfSupplyStateCode: string; taxTreatment: 'cgst_sgst' | 'cgst_utgst' | 'igst'; freightTaxablePaise: number; freightTaxRateBps: number | null }) =>
    apiClient.post<TaxPreview>('/admin/tax/preview', data),
  getPriceHistory: (id: string) => apiClient.get<{ productId: string; scope: string; records: { price: string; observation: string; observedAt: string }[] }>(`/admin/products/${encodeURIComponent(id)}/price-history`),
  getPublicBusiness: () => apiClient.get<PublicBusinessInformation | null>('/admin/public-business'),
  updatePublicBusiness: (data: PublicBusinessInformation) => apiClient.put<PublicBusinessInformation>('/admin/public-business', data),
  getVerificationQueue: (role: 'vendor' | 'driver', status: 'pending' | 'approved' | 'rejected') =>
    apiClient.get<any>(`/admin/verifications?role=${role}&status=${status}`),

  decideVerification: (userId: string, approve: boolean, reason?: string) =>
    apiClient.post<any>(`/admin/verifications/${userId}/decision`, { approve, reason }),

  getOverview: () => apiClient.get<any>('/admin/overview'),
  
  getOrders: (params?: { status?: string; search?: string; page?: number; limit?: number }) => {
    const query = new URLSearchParams();
    if (params?.status) query.set('status', params.status);
    if (params?.search) query.set('search', params.search);
    if (params?.page) query.set('page', params.page.toString());
    if (params?.limit) query.set('limit', params.limit.toString());
    const qs = query.toString();
    return apiClient.get<any>(`/admin/orders${qs ? `?${qs}` : ''}`);
  },

  getOrderDetail: (orderId: string) => apiClient.get<any>(`/admin/orders/${orderId}`),

  updateOrderStatus: (orderId: string, status: string, reason?: string) =>
    apiClient.post(`/admin/orders/${orderId}/status`, { status, reason }),

  reassignDriver: (orderId: string, driverId: string, reason?: string) =>
    apiClient.post(`/admin/orders/${orderId}/reassign-driver`, { driverId, reason }),

  getMerchants: (params?: { status?: string; search?: string; page?: number; limit?: number }) => {
    const query = new URLSearchParams();
    if (params?.status) query.set('status', params.status);
    if (params?.search) query.set('search', params.search);
    if (params?.page) query.set('page', params.page.toString());
    if (params?.limit) query.set('limit', params.limit.toString());
    const qs = query.toString();
    return apiClient.get<any>(`/admin/merchants${qs ? `?${qs}` : ''}`);
  },

  getMerchantDetail: (merchantId: string) => apiClient.get<any>(`/admin/merchants/${merchantId}`),

  verifyMerchant: (merchantId: string, verified: boolean, isOnline: boolean = true, reason?: string) =>
    apiClient.post('/admin/merchants/verify', { merchantId, verified, is_online: isOnline, reason }),

  updateMerchant: (merchantId: string, data: any) =>
    apiClient.post(`/admin/merchants/${merchantId}/update`, data),

  toggleMerchant: (data: { merchantId: string; field?: string }) =>
    apiClient.post('/admin/merchants/toggle', data),

  getProducts: (params?: { category?: string; brand?: string; search?: string; status?: string; page?: number; limit?: number }) => {
    const query = new URLSearchParams();
    if (params?.category) query.set('category', params.category);
    if (params?.brand) query.set('brand', params.brand);
    if (params?.search) query.set('search', params.search);
    if (params?.status) query.set('status', params.status);
    if (params?.page) query.set('page', params.page.toString());
    if (params?.limit) query.set('limit', params.limit.toString());
    const qs = query.toString();
    return apiClient.get<any>(`/admin/products${qs ? `?${qs}` : ''}`);
  },

  createProduct: (data: any) => apiClient.post('/admin/products', data),

  updateProduct: (productId: string, data: any) => apiClient.put(`/admin/products/${productId}`, data),

  deleteProduct: (productId: string) => apiClient.delete(`/admin/products/${productId}`),

  approveProduct: (productId: string) => apiClient.post(`/admin/products/${productId}/approve`, {}),

  rejectProduct: (productId: string, reason: string) => apiClient.post(`/admin/products/${productId}/reject`, { reason }),

  getCategories: () => apiClient.get<any[]>('/admin/categories'),

  saveCategory: (data: any) => apiClient.post('/admin/categories', data),

  deleteCategory: (categoryId: string) => apiClient.delete(`/admin/categories/${categoryId}`),

  uploadImage: (file: File) => apiClient.upload(file),

  getBuyers: (params?: { search?: string; page?: number; limit?: number }) => {
    const query = new URLSearchParams();
    if (params?.search) query.set('search', params.search);
    if (params?.page) query.set('page', params.page.toString());
    if (params?.limit) query.set('limit', params.limit.toString());
    const qs = query.toString();
    return apiClient.get<any>(`/admin/buyers${qs ? `?${qs}` : ''}`);
  },

  toggleUserStatus: (userId: string, field: string = 'is_active') =>
    apiClient.post('/admin/users/toggle', { userId, field }),

  getDrivers: (params?: { search?: string; page?: number; limit?: number }) => {
    const query = new URLSearchParams();
    if (params?.search) query.set('search', params.search);
    if (params?.page) query.set('page', params.page.toString());
    if (params?.limit) query.set('limit', params.limit.toString());
    const qs = query.toString();
    return apiClient.get<any>(`/admin/drivers${qs ? `?${qs}` : ''}`);
  },

  getTrips: (params?: { status?: string; search?: string; page?: number; limit?: number }) => {
    const query = new URLSearchParams();
    if (params?.status) query.set('status', params.status);
    if (params?.search) query.set('search', params.search);
    if (params?.page) query.set('page', params.page.toString());
    if (params?.limit) query.set('limit', params.limit.toString());
    const qs = query.toString();
    return apiClient.get<any>(`/admin/trips${qs ? `?${qs}` : ''}`);
  },

  updateTripStatus: (tripId: string, status: string) =>
    apiClient.post('/admin/trips/status', { tripId, status }),

  getPayments: (params?: { status?: string; search?: string; page?: number; limit?: number }) => {
    const query = new URLSearchParams();
    if (params?.status) query.set('status', params.status);
    if (params?.search) query.set('search', params.search);
    if (params?.page) query.set('page', params.page.toString());
    if (params?.limit) query.set('limit', params.limit.toString());
    const qs = query.toString();
    return apiClient.get<any>(`/admin/payments${qs ? `?${qs}` : ''}`);
  },

  getPaymentExceptions: (kind: PaymentExceptionKind, page: number) =>
    apiClient.get<{ items: PaymentExceptionRow[]; totalCount: number; gatewayConfigured: boolean }>(
      `/admin/payments/exceptions?kind=${kind}&page=${page}&limit=15`,
    ),

  getOrderLedger: (orderId: string) =>
    apiClient.get<OrderLedger>(`/admin/settlements/orders/${encodeURIComponent(orderId)}`),

  reconcileOrderCredit: (orderId: string, amountPaise: number, feePaise: number, deductedRefundsPaise: number, reference: string) =>
    apiClient.post(`/admin/settlements/orders/${encodeURIComponent(orderId)}/bank-credit`, { amountPaise, feePaise, deductedRefundsPaise, reference }),

  reconcileRefundDebit: (orderId: string, refundId: string, amountPaise: number, reference: string) =>
    apiClient.post<{ id: string }>(
      `/admin/settlements/orders/${encodeURIComponent(orderId)}/refunds/${encodeURIComponent(refundId)}/bank-debit`,
      { amountPaise, reference },
    ),

  getSettlementPayee: (kind: SettlementParty, id: string, page: number) =>
    apiClient.get<SettlementStatement>(`/admin/settlements/payees/${kind}/${encodeURIComponent(id)}?page=${page}`),

  verifySettlementPayee: (kind: SettlementParty, id: string, accountLastFour: string, reference: string) =>
    apiClient.put(`/admin/settlements/payees/${kind}/${encodeURIComponent(id)}/verification`, { accountLastFour, reference }),

  requestSettlementPayout: (kind: SettlementParty, id: string, amountPaise: number, requestKey: string) =>
    apiClient.post(`/admin/settlements/payees/${kind}/${encodeURIComponent(id)}/payouts`, { amountPaise }, { 'Idempotency-Key': requestKey }),

  updateSettlementPayout: (id: string, state: PayoutDecision, evidence?: string) =>
    apiClient.post(`/admin/settlements/payouts/${encodeURIComponent(id)}/status`, { state, evidence }),

  getCashReconciliation: (day: string, page: number) =>
    apiClient.get<{ day: string; totalCount: number; drivers: CashReconciliationRow[] }>(
      `/admin/payments/cash-reconciliation?day=${encodeURIComponent(day)}&page=${page}&limit=15`,
    ),

  checkPaymentException: (kind: PaymentExceptionKind, id: string) =>
    apiClient.post<{ result: 'resolved' | 'pending' | 'check_failed' }>(
      `/admin/payments/exceptions/${kind}/${encodeURIComponent(id)}/check`, {},
    ),

  processRefund: (orderId: string, amount: number | null, reason: string, key: string) =>
    apiClient.post<{ amount: number; status: string }>('/admin/payments/refund', { orderId, amount, reason }, { 'Idempotency-Key': key }),

  reconcileCash: (orderId: string, amountPaise: number, reference: string, key: string) =>
    apiClient.post(`/admin/payments/${encodeURIComponent(orderId)}/cash-remittance`, { amountPaise, reference }, { 'Idempotency-Key': key }),

  getBoqQuotes: (params?: { status?: string; page?: number; limit?: number }) => {
    const query = new URLSearchParams();
    if (params?.status) query.set('status', params.status);
    if (params?.page) query.set('page', params.page.toString());
    if (params?.limit) query.set('limit', params.limit.toString());
    const qs = query.toString();
    return apiClient.get<any>(`/admin/boq-quotes${qs ? `?${qs}` : ''}`);
  },

  updateBoqQuote: (quoteId: string, status: string, estimatedTotal?: number) =>
    apiClient.post(`/admin/boq-quotes/${quoteId}/status`, { status, estimated_total: estimatedTotal }),

  downloadBoqAttachment: async (quoteId: string) => {
    const response = await fetch(`${API_BASE_URL}/buyer/boq-quotes/${encodeURIComponent(quoteId)}/attachment`, {
      headers: { Authorization: `Bearer ${apiClient.getToken() ?? ''}` },
    });
    if (!response.ok) throw new Error('Could not download the BOQ attachment.');
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement('a');
    link.href = url;
    link.download = 'bill-of-quantities.pdf';
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  },

  getCommodityRates: () => apiClient.get<any[]>('/admin/commodity-rates'),

  updateCommodityRate: (data: { id: string; wholesale_rate: number; trend?: string; change_percent?: number }) =>
    apiClient.post('/admin/commodity-rates', data),

  getDeals: () => apiClient.get<Promotion[]>('/admin/deals'),

  getPromotionSkus: () => apiClient.get<PromotionSku[]>('/admin/deals/skus'),

  saveDeal: (data: Partial<PromotionTerms> & { id?: string; status?: Promotion['status'] }) =>
    apiClient.post('/admin/deals', data),

  deleteDeal: (dealId: string) => apiClient.delete(`/admin/deals/${dealId}`),

  getDisputes: () => apiClient.get<any[]>('/admin/disputes'),

  getCaseMessages: (caseId: string, offset = 0) => apiClient.get<{ messages: { id: string; sender: string; body: string; createdAt: string }[]; hasMore: boolean; canReply: boolean }>(`/admin/disputes/${encodeURIComponent(caseId)}/messages?offset=${offset}`),
  sendCaseMessage: (caseId: string, body: string, key: string) => apiClient.post(`/admin/disputes/${encodeURIComponent(caseId)}/messages`, { body }, { 'Idempotency-Key': key }),

  recordReturn: (disputeId: string, data: { orderItemId: string; quantity: number; disposition: string; note: string; confirmReceived: true }, key: string) =>
    apiClient.post(`/admin/disputes/${encodeURIComponent(disputeId)}/returns`, data, { 'Idempotency-Key': key }),

  recordDamagedAction: (receiptId: string, data: { quantity: number; action: string; note: string; confirmAction: true }, key: string) =>
    apiClient.post(`/admin/return-receipts/${encodeURIComponent(receiptId)}/damaged-actions`, data, { 'Idempotency-Key': key }),

  refundDispute: (disputeId: string, amountPaise: number, reason: string, key: string) =>
    apiClient.post<{ id: string; status: string; reference: string }>(
      `/admin/disputes/${encodeURIComponent(disputeId)}/refund`, { amountPaise, reason }, { 'Idempotency-Key': key },
    ),

  updateDispute: (disputeId: string, status: string, resolutionNotes: string) =>
    apiClient.post(`/admin/disputes/${disputeId}`, { status, resolutionNotes }),

  getTemplates: () => apiClient.get<any[]>('/admin/templates'),

  updateTemplate: (templateId: string, bodyText: string, subject?: string, isActive: boolean = true) =>
    apiClient.post(`/admin/templates/${templateId}`, { templateId, subject, bodyText, isActive }),

  getSettings: () => apiClient.get<any>('/admin/settings'),

  updateSettings: (data: any) => apiClient.post('/admin/settings', data),

  getSellerTaxProfile: () => apiClient.get<SellerTaxProfileResponse>('/admin/tax/seller'),
  updateSellerTaxProfile: (data: SellerTaxProfile) => apiClient.put<SellerTaxProfileResponse>('/admin/tax/seller', data),
  getProductTaxProfile: (id: string) => apiClient.get<ProductTaxProfileResponse>(`/admin/tax/products/${encodeURIComponent(id)}`),
  updateProductTaxProfile: (id: string, data: ProductTaxProfile) => apiClient.put<ProductTaxProfileResponse>(`/admin/tax/products/${encodeURIComponent(id)}`, data),

  getAuditLogs: (limit: number = 50) => apiClient.get<any[]>(`/admin/audit-logs?limit=${limit}`),
};

export interface SellerTaxProfile {
  legalName: string;
  gstin: string;
  address: string;
  stateName: string;
  stateCode: string;
  pincode: string;
  eInvoiceStatus: 'unknown' | 'required' | 'not_required';
}

export interface SellerTaxProfileResponse {
  configured: boolean;
  profile: SellerTaxProfile | null;
  updatedAt: string | null;
  invoicingAvailable: boolean;
}

export interface ProductTaxProfile { hsn: string; unitCode: string; taxRateBps: number }
export interface ProductTaxProfileResponse { productId: string; profile: ProductTaxProfile | null; appliedToCheckout: boolean }

export type PaymentExceptionKind = 'event' | 'setup' | 'refund';
export type SettlementParty = 'vendor' | 'driver';
export type PayoutDecision = 'approved' | 'paid' | 'failed' | 'reversed';

export interface SettlementPayout {
  id: string;
  amountPaise: number;
  accountLastFour: string;
  state: 'requested' | PayoutDecision;
  bankReference: string | null;
}

export interface SettlementStatement {
  name: string;
  accountLastFour: string | null;
  earnedPaise: number;
  paidPaise: number;
  reservedPaise: number;
  balancePaise: number;
  paymentHold: boolean;
  releaseEnabled: boolean;
  payouts: SettlementPayout[];
  entries: { id: string; orderId: string; kind: string; amountPaise: number; createdAt: string }[];
  totalCount: number;
}

export interface OrderLedger {
  terms: {
    vendorId: string; grossPaise: number; materialsPaise: number; freightPaise: number;
    estimatedTaxPaise: number; driverFarePaise: number; commissionBps: number;
  } | null;
  entries: {
    id: string; kind: string; amountPaise: number; vendorPaise: number; driverPaise: number;
    commissionPaise: number; reference: string | null; createdAt: string; refundId: string | null;
  }[];
  refunds: { id: string; providerId: string | null; amountPaise: number; bankDebitedPaise: number }[];
  creditOffsetPaise: number;
  unmatchedRefundPaise: number;
}

export interface CashReconciliationRow {
  driverId: string;
  name: string;
  openingPaise: number;
  collectedPaise: number;
  remittedPaise: number;
  closingPaise: number;
}

export interface PaymentExceptionRow {
  id: string;
  kind: PaymentExceptionKind;
  orderId?: string | null;
  paymentId?: string;
  reference: string;
  amountPaise: number;
  status: string;
  openedAt: string | null;
  checkedAt: string | null;
}
