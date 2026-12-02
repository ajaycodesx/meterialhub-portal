const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');

function clientWith(fetch) {
  const values = new Map();
  const localStorage = {
    getItem: key => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
    removeItem: key => values.delete(key),
  };
  const source = fs.readFileSync(path.join(__dirname, '../lib/api.ts'), 'utf8');
  const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText;
  const module = { exports: {} };
  vm.runInNewContext(code, {
    module, exports: module.exports, process: { env: {} }, localStorage,
    window: { dispatchEvent() {} }, Event: class {}, FormData, fetch, Error,
  });
  return { ...module.exports, localStorage };
}

test('failed login does not invalidate an existing buyer session', async () => {
  let authorization;
  const { apiClient, authApi } = clientWith(async (_url, options) => {
    authorization = options.headers.Authorization;
    return { ok: false, status: 401, json: async () => ({ detail: 'Incorrect password' }) };
  });
  apiClient.setToken('existing-session');
  await assert.rejects(authApi.login('buyer@example.com', 'wrong'));
  assert.equal(authorization, undefined);
  assert.equal(apiClient.getToken(), 'existing-session');
});

test('sign in waits for the preceding server logout to finish', async () => {
  let finishLogout;
  const requests = [];
  const { apiClient, authApi } = clientWith(async (url) => {
    requests.push(url);
    if (url.endsWith('/auth/logout')) return new Promise(resolve => { finishLogout = resolve; });
    return { ok: true, json: async () => ({ data: { access_token: 'new-session' } }) };
  });
  apiClient.setToken('old-session');
  const logout = apiClient.signOut();
  const login = authApi.login('buyer@example.com', 'password');
  await Promise.resolve();
  assert.equal(requests.length, 1);
  finishLogout({ ok: true });
  await logout;
  assert.equal((await login).access_token, 'new-session');
  assert.equal(requests.length, 2);
});

test('unauthorized response clears only the token used by that request', async () => {
  let finishRequest;
  const { apiClient } = clientWith(() => new Promise(resolve => { finishRequest = resolve; }));
  apiClient.setToken('old-session');
  const pending = apiClient.get('/buyer/orders');
  apiClient.setToken('new-session');
  finishRequest({ ok: false, status: 401, json: async () => ({ detail: 'Expired' }) });
  await assert.rejects(pending);
  assert.equal(apiClient.getToken(), 'new-session');
});
