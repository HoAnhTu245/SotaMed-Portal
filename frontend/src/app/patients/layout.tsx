"use client";

import type { ReactNode } from "react";
import { AuthGuard } from "@/components/AuthGuard";
import { DoctorShell } from "@/components/DoctorShell";

export default function DoctorPortalLayout({ children }: { children: ReactNode }) {
  return (
    <AuthGuard requiredRole="DOCTOR">
      {(user) => <DoctorShell user={user}>{children}</DoctorShell>}
    </AuthGuard>
  );
}
