const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');

function renderCart(weightKg) {
  const source = fs.readFileSync(path.join(__dirname, '../components/buyer/CartVehicleSelection.tsx'), 'utf8');
  const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } }).outputText;
  const module = { exports: {} };
  const mocks = {
    'react': React,
    'react/jsx-runtime': require('react/jsx-runtime'),
    'react-icons/fa6': new Proxy({}, { get: () => () => null }),
    '../../lib/api': { getMediaUrl: value => value },
    '../../lib/pricing': { unitPrice: product => product.price, cartQuantityLimit: () => 500 },
    '../ui/Button': { Button: props => React.createElement('button', { disabled: props.disabled }, props.children) },
    './PageBanner': { PageBanner: () => null },
  };
  vm.runInNewContext(code, { module, exports: module.exports, require: name => {
    if (!(name in mocks)) throw new Error(`Unexpected import: ${name}`);
    return mocks[name];
  } });
  return renderToStaticMarkup(React.createElement(module.exports.CartVehicleSelection, {
    merchant: { name: 'Test store', address: 'Test address', verified: true },
    cartItems: [{ product: { id: 'sku', title: 'Material', price: 100, unit: 'bag', moq: 1, stockQty: 500, weightKg, image: '/item.png' }, quantity: 1 }],
    onUpdateQuantity() {}, onRemoveItem() {}, onBackToCatalog() {}, onProceedToCheckout() {},
  }));
}

test('cart does not promise an unquoted vehicle, freight fee or ETA', () => {
  const html = renderCart(100);
  assert.match(html, /Delivery charges and serviceability are calculated/);
  assert.match(html, /Estimated materials subtotal/);
  assert.doesNotMatch(html, /Allocated Freight Charge|ETA:|Selected vehicle/);
  assert.match(html, /<button>Proceed to Checkout/);
});

test('cart blocks loads exceeding the server 25-tonne limit', () => {
  const html = renderCart(25001);
  assert.match(html, /exceeds the current 25-tonne delivery limit/);
  assert.match(html, /<button disabled="">Proceed to Checkout/);
});
