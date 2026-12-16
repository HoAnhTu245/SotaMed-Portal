"use client";

import { useEffect, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { clearSession, getAccessToken, getCachedUser, type AuthUser, type UserRole } from "@/lib/auth";
import { fetchCurrentUser } from "@/lib/api";

interface AuthGuardProps {
  requiredRole: UserRole;
  children: (user: AuthUser) => ReactNode;
}

export function AuthGuard({ requiredRole, children }: AuthGuardProps) {
  const router = useRouter();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [checking, setChecking] = useState(true);

  useEffect(() => {
    let active = true;
    async function verify() {
      const token = getAccessToken();
      if (!token) {
        clearSession();
        router.replace("/login");
        return;
      }

      const cached = getCachedUser();
      if (cached && cached.role === requiredRole) {
        if (active) {
          setUser(cached);
          setChecking(false);
        }
      }

      try {
        const fresh = await fetchCurrentUser();
        if (!active) {
          return;
        }
        if (fresh.role !== requiredRole) {
          router.replace(fresh.role === "ADMIN" ? "/admin" : "/patients");
          return;
        }
        setUser(fresh);
      } catch {
        if (active) {
          clearSession();
          router.replace("/login");
        }
      } finally {
        if (active) {
          setChecking(false);
        }
      }
    }
    void verify();
    return () => {
      active = false;
    };
  }, [requiredRole, router]);

  if (checking || !user) {
    return (
      <main className="min-h-screen flex items-center justify-center p-6">
        <div className="card text-center max-w-sm w-full">
          <p className="font-semibold">Đang xác thực phiên làm việc...</p>
        </div>
      </main>
    );
  }

  return <>{children(user)}</>;
}
