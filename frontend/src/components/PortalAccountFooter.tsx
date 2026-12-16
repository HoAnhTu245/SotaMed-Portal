"use client";

import { useRouter } from "next/navigation";
import { getRoleDisplayLabel, type AuthUser } from "@/lib/auth";
import { logout } from "@/lib/api";
import { ThemeToggle } from "./ThemeToggle";

interface PortalAccountFooterProps {
  user: AuthUser;
  collapsed?: boolean;
}

export function PortalAccountFooter({ user, collapsed = false }: PortalAccountFooterProps) {
  const router = useRouter();
  const displayName = user.full_name || user.username;
  const roleLabel = getRoleDisplayLabel(user);

  async function handleLogout() {
    await logout();
    router.replace("/login");
  }

  return (
    <footer className="portal-account-footer" aria-label="Thông tin tài khoản">
      <div className="portal-account-row">
        {!collapsed && (
          <div className="portal-account-meta">
            <span className="portal-account-name" title={displayName}>
              {displayName}
            </span>
            <span className="portal-account-role">{roleLabel}</span>
          </div>
        )}
        <ThemeToggle />
      </div>

      <button
        type="button"
        className="portal-logout"
        onClick={handleLogout}
        aria-label="Đăng xuất"
        title="Đăng xuất"
      >
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
        {!collapsed && <span>Đăng xuất</span>}
      </button>
    </footer>
  );
}
