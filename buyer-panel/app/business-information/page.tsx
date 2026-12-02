'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { buyerApi, type PublicBusinessInformation } from '../../lib/api';

export default function BusinessInformationPage() {
  const [data, setData] = useState<PublicBusinessInformation | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    buyerApi.getPublicBusiness().then(result => { if (active) setData(result); })
      .catch(() => { if (active) setError('Business details are temporarily unavailable.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);
  return <main className="mx-auto grid w-full max-w-5xl gap-5 px-4 py-8 sm:px-6">
    <Link href="/" className="w-fit text-sm font-medium text-orange-600">← Back to home</Link>
    <h1 className="text-2xl font-medium text-slate-900">Business details and policies</h1>
    {loading ? <p role="status">Loading details…</p> : error ? <p role="alert">{error}</p> : !data ?
      <p>Business details and policies have not been published.</p> : <>
        <section className="grid gap-4 rounded-2xl bg-white p-6 shadow-sm"><h2 className="text-lg font-medium">Business and customer care</h2>
          <p>{data.legalName}</p><p className="whitespace-pre-wrap">{data.address}</p>
          <p>Email: <a className="text-orange-700 underline" href={`mailto:${data.customerCareEmail}`}>{data.customerCareEmail}</a></p>
          <p>Phone: {data.customerCarePhone}</p>
        </section>
        <section className="grid gap-3 rounded-2xl bg-white p-6 shadow-sm"><h2 className="text-lg font-medium">Grievance officer</h2>
          <p>{data.grievanceOfficerName} · {data.grievanceOfficerDesignation}</p>
          <p>Email: <a className="text-orange-700 underline" href={`mailto:${data.grievanceEmail}`}>{data.grievanceEmail}</a></p>
          <p>Phone: {data.grievancePhone}</p>
        </section>
        {([['Terms of sale', data.terms], ['Privacy notice', data.privacy], ['Returns, refunds and cancellation', data.returns]] as const).map(([title, content]) =>
          <section key={title} className="grid gap-3 rounded-2xl bg-white p-6 shadow-sm"><h2 className="text-lg font-medium">{title}</h2><p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-slate-700">{content}</p></section>)}
      </>}
  </main>;
}
