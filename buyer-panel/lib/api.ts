import type { BuyerCatalog, OrderCalculation, ProductDetailResponse, SavedSite } from '../types/buyer';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8080/api/v1';

export interface PublicBusinessInformation {
  legalName: string; address: string; customerCareEmail: string; customerCarePhone: string;
  grievanceOfficerName: string; grievanceOfficerDesignation: string; grievanceEmail: string; grievancePhone: string;
  terms: string; privacy: string; returns: string;
}

export interface BuyerNotification {
  id: string; orderId: string; type: string; title: string; message: string;
  createdAt: string; read: boolean;
}

export interface DevelopmentTaxScenario {
  placeOfSupplyStateCode: string;
  taxTreatment: 'cgst_sgst' | 'cgst_utgst' | 'igst';
  freightTaxRateBps: number;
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
    Object.setPrototypeOf(this, ApiError.prototype);
  }
}

class ApiClient {
  private baseUrl: string;
  private token: string | null = null;
  private signOutInFlight: Promise<void> | null = null;

  constructor(baseUrl: string = API_BASE_URL) {
    this.baseUrl = baseUrl;
    if (typeof window !== 'undefined') {
      this.token = localStorage.getItem('buyer_access_token') || localStorage.getItem('access_token');
    }
  }

  setToken(token: string | null) {
    this.token = token;
    if (typeof window !== 'undefined') {
      if (token) {
        localStorage.setItem('buyer_access_token', token);
        localStorage.setItem('access_token', token);
      } else {
        localStorage.removeItem('buyer_access_token');
        localStorage.removeItem('access_token');
      }
      window.dispatchEvent(new Event('buyer-auth-change'));
    }
  }

  getToken(): string | null {
    if (typeof window !== 'undefined') {
      const stored = localStorage.getItem('buyer_access_token') || localStorage.getItem('access_token');
      this.token = stored;
    }
    return this.token;
  }

  async signOut(): Promise<void> {
    const token = this.getToken();
    this.setToken(null);
    if (!token) return this.signOutInFlight ?? undefined;
    const pending = (async () => {
      try {
        await fetch(`${this.baseUrl}/auth/logout`, {
          method: 'POST',
          headers: { Authorization: `Bearer ${token}` },
        });
      } catch { /* Local sign-out still completes if the server is unreachable. */ }
    })();
    this.signOutInFlight = pending;
    try { await pending; } finally { if (this.signOutInFlight === pending) this.signOutInFlight = null; }
  }

  async waitForSignOut(): Promise<void> {
    await this.signOutInFlight;
  }

  private async request<T>(
    endpoint: string,
    options: RequestInit & { _isRetry?: boolean } = {}
  ): Promise<T> {
    const url = `${this.baseUrl}${endpoint}`;

    if (typeof window !== 'undefined') {
      const stored = localStorage.getItem('buyer_access_token') || localStorage.getItem('access_token');
      this.token = stored;
    }

    const headers: Record<string, string> = {
      ...(options.headers as Record<string, string>),
    };

    if (!(options.body instanceof FormData)) {
      headers['Content-Type'] = 'application/json';
    }

    const requestToken = endpoint === '/auth/login' || endpoint === '/auth/register' ? null : this.token;
    if (requestToken) {
      headers['Authorization'] = `Bearer ${requestToken}`;
    }

    try {
      const response = await fetch(url, {
        ...options,
        headers,
      });

      let data: any = null;
      try {
        data = await response.json();
      } catch {
        data = null;
      }

      if (!response.ok) {
        if (response.status === 401 && requestToken && this.getToken() === requestToken) {
          this.setToken(null);
        }
        const errorMsg = data?.message || data?.detail || `HTTP ${response.status} Request Failed`;
        throw new ApiError(response.status, errorMsg);
      }

      return data?.data !== undefined ? data.data : data;
    } catch (error: any) {
      if (error instanceof ApiError || error?.name === 'ApiError' || typeof error?.status === 'number') {
        throw error;
      }
      throw new Error(error?.message || 'Network error or unable to reach server');
    }
  }

  async get<T>(endpoint: string): Promise<T> {
    return this.request<T>(endpoint, { method: 'GET' });
  }

  async post<T>(endpoint: string, body: unknown, headers?: Record<string, string>): Promise<T> {
    return this.request<T>(endpoint, {
      method: 'POST',
      body: JSON.stringify(body),
      headers,
    });
  }

  async put<T>(endpoint: string, body: any): Promise<T> {
    return this.request<T>(endpoint, {
      method: 'PUT',
      body: JSON.stringify(body),
    });
  }

  async delete<T>(endpoint: string): Promise<T> {
    return this.request<T>(endpoint, { method: 'DELETE' });
  }

  async patch<T>(endpoint: string, body: unknown): Promise<T> {
    return this.request<T>(endpoint, { method: 'PATCH', body: JSON.stringify(body) });
  }

  async postForm<T>(endpoint: string, body: FormData): Promise<T> {
    return this.request<T>(endpoint, { method: 'POST', body });
  }
}

export const apiClient = new ApiClient();

export const authApi = {
  login: async (phoneOrEmail: string, password: string) => {
    await apiClient.waitForSignOut();
    return apiClient.post('/auth/login', { phone_or_email: phoneOrEmail, password });
  },

  register: async (data: { name: string; email: string; phone: string; password: string; role: string }) => {
    await apiClient.waitForSignOut();
    return apiClient.post('/auth/register', data);
  },

  getProfile: () => apiClient.get('/auth/me'),

  updateName: (name: string) => apiClient.patch<{ name: string }>('/auth/me', { name }),

  saveSite: (data: Omit<SavedSite, 'id'>, id?: string) => id
    ? apiClient.put<{ saved_addresses: SavedSite[] }>(`/auth/me/sites/${encodeURIComponent(id)}`, data)
    : apiClient.post<{ saved_addresses: SavedSite[] }>('/auth/me/sites', data),

  deleteSite: (id: string) => apiClient.delete<{ saved_addresses: SavedSite[] }>(`/auth/me/sites/${encodeURIComponent(id)}`),
};

type DisputeItemSelection = { orderItemId: string; quantity: number };
export type DisputeOrderItem = DisputeItemSelection & { title: string; unit: string };

export interface BuyerBillingProfile {
  legalName: string;
  gstin: string | null;
  address: string;
  stateName: string;
  stateCode: string;
  pincode: string;
}

export const buyerApi = {
  getNotifications: (offset = 0, limit = 50) => apiClient.get<{ unreadCount: number; hasMore: boolean; notifications: BuyerNotification[] }>(`/buyer/notifications?offset=${offset}&limit=${limit}`),
  markNotificationRead: (id: string) => apiClient.post<{ read: boolean }>(`/buyer/notifications/${encodeURIComponent(id)}/read`, {}),
  markAllNotificationsRead: () => apiClient.post<{ markedRead: number }>('/buyer/notifications/read-all', {}),
  getPublicBusiness: () => apiClient.get<PublicBusinessInformation | null>('/buyer/business-information'),
  getBillingProfile: () => apiClient.get<{ profile: BuyerBillingProfile | null }>('/buyer/billing-profile'),
  saveBillingProfile: (data: BuyerBillingProfile) => apiClient.put<{ profile: BuyerBillingProfile }>('/buyer/billing-profile', data),
  getHome: () => apiClient.get('/buyer/home'),
  getPaymentMethods: () => apiClient.get<string[]>('/buyer/payment-methods'),
  getProduct: (productId: string) => apiClient.get<ProductDetailResponse>(`/buyer/products/${encodeURIComponent(productId)}`),

  getCatalog: (params?: { category?: string; brand?: string; merchant_id?: string; query?: string }) => {
    const queryString = new URLSearchParams(params).toString();
    return apiClient.get<BuyerCatalog>(`/buyer/catalog${queryString ? `?${queryString}` : ''}`);
  },

  calculateOrder: (data: {
    items: { productId: string; quantity: number }[];
    pincode?: string;
    deliveryAddress?: string;
    distanceKm?: number;
    craneNeeded: boolean;
    merchantId?: string;
    deliveryLatitude?: number;
    deliveryLongitude?: number;
    developmentTaxScenario?: DevelopmentTaxScenario;
  }) => apiClient.post<OrderCalculation>('/buyer/calculate-order', data),

  createOrder: (data: {
    merchantId: string;
    items: { productId: string; quantity: number }[];
    deliveryAddress: string;
    pincode: string;
    siteConstraints: { roadWidth: string; craneNeeded: boolean; unloadingTimeSlot: string };
    paymentMode: string;
    deliveryLatitude?: number;
    deliveryLongitude?: number;
    expectedGrandTotal?: number;
    developmentTaxScenario?: DevelopmentTaxScenario;
    expectedTaxFingerprint?: string;
  }, checkoutKey: string) => apiClient.post<{ orderId: string; status: string }>('/buyer/orders', data, {
    'Idempotency-Key': checkoutKey,
  }),

  getOrders: () => apiClient.get('/buyer/orders'),
  recoverCheckout: (key: string) => apiClient.get<{orderId: string; status: string}>(`/buyer/checkout-attempts/${encodeURIComponent(key)}`),
  getOrderTracking: <T = unknown>(orderId: string) => apiClient.get<T>(`/buyer/orders/${encodeURIComponent(orderId)}/tracking`),
  getOrderTaxSnapshot: (orderId: string) => apiClient.get<{ kind: string }>(`/buyer/orders/${encodeURIComponent(orderId)}/tax-snapshot`),

  downloadTestInvoicePreview: async (orderId: string) => {
    const response = await fetch(`${API_BASE_URL}/buyer/orders/${encodeURIComponent(orderId)}/test-invoice-preview`, {
      headers: { Authorization: `Bearer ${apiClient.getToken() ?? ''}` },
    });
    if (!response.ok) {
      const error = await response.json().catch(() => null);
      throw new Error(error?.detail || 'Unable to download the test preview.');
    }
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement('a');
    link.href = url;
    link.download = 'test-invoice-preview.html';
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  },

  downloadOrderReceipt: async (orderId: string) => {
    const response = await fetch(`${API_BASE_URL}/buyer/orders/${encodeURIComponent(orderId)}/receipt`, {
      headers: { Authorization: `Bearer ${apiClient.getToken() ?? ''}` },
    });
    if (!response.ok) {
      const error = await response.json().catch(() => null);
      throw new Error(error?.detail || 'Unable to download the receipt.');
    }
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement('a');
    link.href = url;
    link.download = `receipt-${orderId}.html`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  },

  submitBoqQuote: (data: {
    projectName: string;
    deliveryPincode: string;
    siteAddress: string;
    rawMaterialsText?: string;
    merchantIds: string[];
  }, attachment?: File) => {
    const form = new FormData();
    form.append('application', JSON.stringify(data));
    if (attachment) form.append('attachment', attachment);
    return apiClient.postForm('/buyer/boq-quotes', form);
  },

  getBoqQuotes: () => apiClient.get('/buyer/boq-quotes'),

  acceptBoqBid: (quoteId: string, bidId: string) => apiClient.post(
    `/buyer/boq-quotes/${encodeURIComponent(quoteId)}/bids/${encodeURIComponent(bidId)}/accept`, {},
  ),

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

  cancelOrder: (orderId: string, reason?: string) =>
    apiClient.post(`/buyer/orders/${orderId}/cancel`, { reason }),

  rateOrder: (orderId: string, rating: number, reviewText?: string) =>
    apiClient.post(`/buyer/orders/${orderId}/rate`, { rating, reviewText }),

  getDisputeItems: (orderId: string) => apiClient.get<DisputeOrderItem[]>(
    `/buyer/orders/${encodeURIComponent(orderId)}/dispute-items`,
  ),

  raiseDispute: (orderId: string, issueType: string, description: string, items: DisputeItemSelection[] = []) =>
    apiClient.post(`/buyer/orders/${encodeURIComponent(orderId)}/dispute`, { issueType, description, items }),

  getCaseMessages: (caseId: string, offset = 0) => apiClient.get<{ messages: { id: string; sender: string; body: string; createdAt: string }[]; hasMore: boolean; canReply: boolean }>(`/buyer/disputes/${encodeURIComponent(caseId)}/messages?offset=${offset}`),
  sendCaseMessage: (caseId: string, body: string, key: string) => apiClient.post(`/buyer/disputes/${encodeURIComponent(caseId)}/messages`, { body }, { 'Idempotency-Key': key }),

};

export const vendorApi = {
  getDashboard: (merchantId?: string) =>
    apiClient.get(`/vendor/dashboard${merchantId ? `?merchant_id=${merchantId}` : ''}`),

  updateStock: (data: { productId: string; newStockQty: number; newPrice?: number }) =>
    apiClient.post('/vendor/update-stock', data),
};

export const driverApi = {
  getFeed: (driverId?: string) =>
    apiClient.get(`/driver/feed${driverId ? `?driver_id=${driverId}` : ''}`),

  updateTripStatus: (data: {
    tripId: string;
    status: string;
    currentLat?: number;
    currentLng?: number;
  }) => apiClient.post('/driver/update-trip-status', data),
};

export const paymentApi = {
  createOrder: (data: { order_id: string; currency?: string; receipt?: string }) =>
    apiClient.post('/payment/create-order', data),
  verifyPayment: (data: { razorpay_order_id: string; razorpay_payment_id: string; razorpay_signature: string }) =>
    apiClient.post('/payment/verify', data),
  getStatus: (paymentId: string) => apiClient.get(`/payment/status/${paymentId}`),
};

export const adminApi = {
  getOverview: () => apiClient.get('/admin/overview'),
};

export function getMediaUrl(src?: string | null): string {
  if (!src) return '/images/hero_banner.png';
  if (src.startsWith('/uploads')) {
    const apiHost = API_BASE_URL.replace('/api/v1', '');
    return `${apiHost}${src}`;
  }
  return src;
}
