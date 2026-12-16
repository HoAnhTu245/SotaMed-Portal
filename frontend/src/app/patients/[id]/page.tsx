import { PatientView } from "@/components/PatientView";

export default async function PatientDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <PatientView patientId={decodeURIComponent(id)} />;
}
