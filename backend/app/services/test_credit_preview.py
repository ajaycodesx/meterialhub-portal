"""A non-issuing development layout for a saved test refund allocation."""
from html import escape


def _text(value) -> str:
    return escape(str(value if value is not None else ''), quote=True)


def _money(paise: int) -> str:
    return f'{paise // 100}.{paise % 100:02d}'


def render_test_credit(payload: dict) -> str:
    rows = []
    for line in payload['items']:
        cells = (line['title'], line['quantity'], line['unitCode'], line['hsn'],
                 _money(line['taxablePaise']), _money(line['taxPaise']), _money(line['totalPaise']))
        rows.append('<tr>' + ''.join(f'<td>{_text(value)}</td>' for value in cells) + '</tr>')
    freight, totals = payload['freight'], payload['totals']
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>Development credit allocation preview</title>
<h1>Development credit allocation preview</h1><p><strong>TEST ONLY — NOT A CREDIT NOTE</strong></p>
<p>This preview does not issue a credit note or alter a refund.</p>
<p>Test order {_text(payload['orderId'])} · Test refund {_text(payload['refundId'])}</p>
<table><thead><tr><th>Material</th><th>Quantity</th><th>Unit</th><th>HSN</th><th>Taxable INR</th><th>Test tax INR</th><th>Total INR</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<p>Freight taxable INR {_money(freight['taxablePaise'])}; test tax INR {_money(freight['taxPaise'])}</p>
<p>CGST INR {_money(totals['cgstPaise'])}; SGST INR {_money(totals['sgstPaise'])}; UTGST INR {_money(totals['utgstPaise'])}; IGST INR {_money(totals['igstPaise'])}</p>
<p><strong>Test allocation total INR {_money(totals['totalPaise'])}</strong></p></html>'''
