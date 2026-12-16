import { AdminUserDetailPanel } from "@/components/admin/AdminUserDetailPanel";

export default async function AdminUserDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <AdminUserDetailPanel userId={Number(id)} />;
}
