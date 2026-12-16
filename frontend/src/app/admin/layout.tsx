"use client";

import type { ReactNode } from "react";
import { AdminShell } from "@/components/AdminShell";
import { AuthGuard } from "@/components/AuthGuard";

export default function AdminPortalLayout({ children }: { children: ReactNode }) {
  return (
    <AuthGuard requiredRole="ADMIN">
      {(user) => <AdminShell user={user}>{children}</AdminShell>}
    </AuthGuard>
  );
}
