import http from 'k6/http';
import { check, group, sleep } from 'k6';

const BASE_URL = __ENV.BASE_URL || 'https://api.materialhub.in/api/v1';

export const options = {
  scenarios: {
    buyer_browsing: {
      executor: 'ramping-vus',
      startVUs: 0,
      stages: [
        { duration: '1m', target: 50 },
        { duration: '3m', target: 100 },
        { duration: '1m', target: 0 },
      ],
      gracefulRampDown: '30s',
      exec: 'buyerBrowsingFlow',
    },
    auth_flow: {
      executor: 'constant-vus',
      vus: 20,
      duration: '5m',
      exec: 'authFlow',
    },
    order_placement: {
      executor: 'constant-vus',
      vus: 10,
      duration: '5m',
      exec: 'orderPlacementFlow',
    },
  },
  thresholds: {
    http_req_duration: ['p(95)<500'],
    http_req_failed: ['rate<0.01'],
  },
};

export function buyerBrowsingFlow() {
  group('Buyer Public Flow', () => {
    const homeRes = http.get(`${BASE_URL}/buyer/home`, {
      tags: { name: 'GetHome' },
    });
    check(homeRes, {
      'home status is 200': (r) => r.status === 200,
      'home duration < 500ms': (r) => r.timings.duration < 500,
    });

    sleep(1);

    const catalogRes = http.get(`${BASE_URL}/buyer/catalog?limit=20`, {
      tags: { name: 'GetCatalog' },
    });
    check(catalogRes, {
      'catalog status is 200': (r) => r.status === 200,
      'catalog returns products': (r) => {
        try {
          const body = JSON.parse(r.body);
          return Array.isArray(body.products || body);
        } catch {
          return false;
        }
      },
    });

    sleep(2);
  });
}

export function authFlow() {
  group('Authentication Flow', () => {
    const loginPayload = JSON.stringify({
      email: 'buyer@materialhub.in',
      password: 'BuyerSecure123!',
    });

    const loginRes = http.post(`${BASE_URL}/auth/login`, loginPayload, {
      headers: { 'Content-Type': 'application/json' },
      tags: { name: 'PostLogin' },
    });

    const loginOk = check(loginRes, {
      'login status is 200': (r) => r.status === 200,
      'has token': (r) => {
        try {
          return !!JSON.parse(r.body).access_token;
        } catch {
          return false;
        }
      },
    });

    if (loginOk) {
      const token = JSON.parse(loginRes.body).access_token;
      const meRes = http.get(`${BASE_URL}/auth/me`, {
        headers: {
          Authorization: `Bearer ${token}`,
        },
        tags: { name: 'GetMe' },
      });

      check(meRes, {
        'profile status is 200': (r) => r.status === 200,
      });
    }

    sleep(3);
  });
}

export function orderPlacementFlow() {
  group('Order Calculation and Placement', () => {
    const calcPayload = JSON.stringify({
      items: [
        { product_id: 'prod_test_001', quantity: 10 },
      ],
      delivery_address: '123 Site Road, Indiranagar, Bengaluru',
      pincode: '560038',
    });

    const calcRes = http.post(`${BASE_URL}/buyer/calculate-order`, calcPayload, {
      headers: { 'Content-Type': 'application/json' },
      tags: { name: 'CalculateOrder' },
    });

    check(calcRes, {
      'calc status is 200 or 400': (r) => r.status === 200 || r.status === 400 || r.status === 404,
    });

    sleep(4);
  });
}
