const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8080/api/v1';

export interface QuoteDetailedTerms {
  items: { description: string; quantity: string; unit: string; lineAmountPaise: number; substituteFor?: string }[];
  deliveryChargePaise: number;
  taxPaise: number;
  deliveryDays: number;
}

export interface StockMovementRecord {
  id: string; kind: string; unit: string; beforeQty: number | null; afterQty: number | null;
  deltaQty: number | null; reason: string | null; orderId: string | null; actorRole: string | null; createdAt: string;
}

export interface VendorSettlementStatement {
  accountLastFour: string | null;
  earnedPaise: number;
  balancePaise: number;
  reservedPaise: number;
  paidPaise: number;
  paymentHold: boolean;
  totalCount: number;
  entries: { id: string; orderId: string; kind: string; amountPaise: number; commissionPaise: number; createdAt: string }[];
  payouts: { id: string; amountPaise: number; state: string; accountLastFour: string; bankReference: string | null }[];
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
      this.token = localStorage.getItem('vendor_access_token');
    }
  }

  setToken(token: string | null) {
    this.token = token;
    if (typeof window !== 'undefined') {
      if (token) {
        localStorage.setItem('vendor_access_token', token);
      } else {
        localStorage.removeItem('vendor_access_token');
      }
    }
  }

  getToken(): string | null {
    if (typeof window !== 'undefined' && !this.token) {
      this.token = localStorage.getItem('vendor_access_token');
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

  async post<T>(endpoint: string, body?: any): Promise<T> {
    return this.request<T>(endpoint, {
      method: 'POST',
      body: body !== undefined ? JSON.stringify(body) : undefined,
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

export const authApi = {
  login: (phoneOrEmail: string, password: string) =>
    apiClient.post('/auth/login', { phone_or_email: phoneOrEmail, password }),

  register: (data: { name: string; email: string; phone: string; password: string; role: string }) =>
    apiClient.post('/auth/register', data),

  onboardVendor: async (application: Record<string, unknown>, proofs: Record<string, File>) => {
    const formData = new FormData();
    formData.append('application', JSON.stringify(application));
    for (const [kind, file] of Object.entries(proofs)) formData.append(kind, file);
    const res = await fetch(`${API_BASE_URL}/auth/onboard/vendor`, {
      method: 'POST',
      body: formData,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new ApiError(res.status, data?.detail || data?.message || 'Merchant application failed');
    }
    return data.data;
  },

  getProfile: () => apiClient.get('/auth/me'),
};

export interface PromotionHistoryRecord {
  dealId: string; dealRate: string; minQuantity: number; status: string;
  expiresAt: string | null; observation: string; observedAt: string;
}

export const vendorApi = {
  getStockHistory: (id: string) => apiClient.get<{ productId: string; records: StockMovementRecord[] }>(`/vendor/products/${encodeURIComponent(id)}/stock-history`),
  getPromotionHistory: (id: string) => apiClient.get<{ records: PromotionHistoryRecord[] }>(`/vendor/products/${encodeURIComponent(id)}/promotion-history`),
  getPriceHistory: (id: string) => apiClient.get<{ productId: string; scope: string; records: { price: string; observation: string; observedAt: string }[] }>(`/vendor/products/${encodeURIComponent(id)}/price-history`),
  getDashboard: () => apiClient.get<any>('/vendor/dashboard'),

  getProfile: () => apiClient.get<any>('/vendor/profile'),

  updateProfile: (data: any) => apiClient.put<any>('/vendor/profile', data),

  toggleOnline: () => apiClient.post<any>('/vendor/toggle-online'),

  getOrders: (params?: { status?: string; search?: string; page?: number; limit?: number }) => {
    const query = new URLSearchParams();
    if (params?.status) query.set('status', params.status);
    if (params?.search) query.set('search', params.search);
    if (params?.page) query.set('page', params.page.toString());
    if (params?.limit) query.set('limit', params.limit.toString());
    const qs = query.toString();
    return apiClient.get<any>(`/vendor/orders${qs ? `?${qs}` : ''}`);
  },

  getOrderDetail: (orderId: string) => apiClient.get<any>(`/vendor/orders/${orderId}`),

  packOrder: (orderId: string) => apiClient.post<any>(`/vendor/orders/${orderId}/pack`),

  rejectOrder: (orderId: string, reason: string) =>
    apiClient.post<any>(`/vendor/orders/${orderId}/reject`, { orderId, status: 'cancelled', reason }),

  getProducts: (params?: { category?: string; search?: string; page?: number; limit?: number }) => {
    const query = new URLSearchParams();
    if (params?.category) query.set('category', params.category);
    if (params?.search) query.set('search', params.search);
    if (params?.page) query.set('page', params.page.toString());
    if (params?.limit) query.set('limit', params.limit.toString());
    const qs = query.toString();
    return apiClient.get<any>(`/vendor/products${qs ? `?${qs}` : ''}`);
  },

  getCategories: () => apiClient.get<any[]>('/vendor/categories'),

  uploadImage: (file: File) => apiClient.upload(file),

  createProduct: (data: any) => apiClient.post<any>('/vendor/products', data),

  updateProduct: (productId: string, data: any) => apiClient.put<any>(`/vendor/products/${productId}`, data),

  deleteProduct: (productId: string) => apiClient.delete<any>(`/vendor/products/${productId}`),

  adjustStock: (productId: string, adjustmentQty: number, reason: string) =>
    apiClient.post<any>(`/vendor/products/${productId}/adjust-stock`, { productId, adjustmentQty, reason }),

  updateStock: (data: { productId: string; newStockQty: number; newPrice?: number }) =>
    apiClient.post('/vendor/update-stock', data),

  updateOrderStatus: (data: { orderId: string; status: string }) =>
    apiClient.post('/vendor/update-order-status', data),

  getBoqQuotes: () => apiClient.get<any[]>('/vendor/boq-quotes'),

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

  submitBoqQuote: (quoteId: string, estimatedTotal: number, notes?: string, validForDays = 7, detailedTerms?: QuoteDetailedTerms) =>
    apiClient.post<any>(`/vendor/boq-quotes/${quoteId}/quote`, { quoteId, estimatedTotal, notes, validForDays, detailedTerms }),

  getCommodityRates: () => apiClient.get<any[]>('/vendor/commodity-rates'),

  getDeals: () => apiClient.get<Promotion[]>('/vendor/deals'),

  getPromotionSkus: () => apiClient.get<PromotionSku[]>('/vendor/deals/skus'),

  proposeDeal: (data: PromotionTerms) => apiClient.post('/vendor/deals/propose', data),

  getSettlements: (page = 1) => apiClient.get<VendorSettlementStatement>(`/vendor/settlements?page=${page}`),
};
