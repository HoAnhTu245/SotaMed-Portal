"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { getAccessToken, getCachedUser } from "@/lib/auth";
import { fetchCurrentUser } from "@/lib/api";

export default function RootRedirectPage() {
  const router = useRouter();

  useEffect(() => {
    let active = true;
    async function resolveTarget() {
      const token = getAccessToken();
      if (!token) {
        router.replace("/login");
        return;
      }
      const cached = getCachedUser();
      if (cached) {
        router.replace(cached.role === "ADMIN" ? "/admin" : "/patients");
        return;
      }
      try {
        const user = await fetchCurrentUser();
        if (!active) {
          return;
        }
        router.replace(user.role === "ADMIN" ? "/admin" : "/patients");
      } catch {
        if (active) {
          router.replace("/login");
        }
      }
    }
    void resolveTarget();
    return () => {
      active = false;
    };
  }, [router]);

  return (
    <main className="min-h-screen flex items-center justify-center p-6">
      <div className="card text-center max-w-sm w-full">
        <p className="font-semibold">Đang chuyển hướng phiên làm việc...</p>
      </div>
    </main>
  );
}
