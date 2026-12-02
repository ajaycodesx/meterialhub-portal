"""Render a non-issuing development document from an immutable test scenario."""
from html import escape


def _text(value) -> str:
    return escape(str(value if value is not None else ''), quote=True)


def _money(paise: int) -> str:
    return f'{paise // 100}.{paise % 100:02d}'


def render_test_invoice(order_id: str, snapshot: dict) -> str:
    seller = snapshot.get('seller') or {}
    billing = snapshot.get('buyerBilling') or {}
    data = snapshot['developmentTax']
    details = {item['productId']: item for item in snapshot['items']}
    rows = []
    for line in data['lines']:
        item = details[line['productId']]
        cells = (item['title'], line['quantity'], line['unitCode'], line['hsn'],
                 f"{line['rateBps'] / 100:g}%", _money(line['taxablePaise']), _money(line['taxPaise']))
        rows.append('<tr>' + ''.join(f'<td>{_text(cell)}</td>' for cell in cells) + '</tr>')
    totals = data['totals']
    freight = data['freight']
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>Development invoice preview</title>
<h1>Development invoice layout preview</h1><p><strong>TEST ONLY — NOT A TAX INVOICE</strong></p>
<p>This preview does not issue an invoice or establish GST compliance.</p>
<p>Test order {_text(order_id)}</p>
<h2>Seller details entered for testing</h2><p>{_text(seller.get('legalName'))}<br>{_text(seller.get('address'))}<br>GSTIN: {_text(seller.get('gstin'))}</p>
<h2>Buyer billing details</h2><p>{_text(billing.get('legalName') or 'Not supplied')}<br>{_text(billing.get('address'))}<br>GSTIN: {_text(billing.get('gstin') or 'Not supplied')}</p>
<p>Assumed place of supply: {_text(data['scenario']['placeOfSupplyStateCode'])}; assumed treatment: {_text(data['scenario']['taxTreatment'])}</p>
<table><thead><tr><th>Material</th><th>Qty</th><th>Unit code</th><th>HSN</th><th>Assumed rate</th><th>Taxable INR</th><th>Test tax INR</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<p>Freight and unloading taxable value INR {_money(freight['taxablePaise'])}; test tax INR {_money(freight['taxPaise'])}</p>
<p>CGST INR {_money(totals['cgstPaise'])}; SGST INR {_money(totals['sgstPaise'])}; UTGST INR {_money(totals['utgstPaise'])}; IGST INR {_money(totals['igstPaise'])}</p>
<p><strong>Test total INR {_money(totals['totalPaise'])}</strong></p></html>'''
