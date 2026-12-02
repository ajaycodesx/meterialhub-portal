import { AdminDashboard } from '../../components/AdminDashboard';

export default async function Page({ searchParams }: { searchParams: Promise<{ sku?: string | string[] }> }) {
  const { sku } = await searchParams;
  return <AdminDashboard initialSlug="deals" promotionSku={typeof sku === 'string' ? sku : undefined} />;
}
