"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { AuthUser } from "@/lib/auth";
import { BrandLockup } from "./BrandLockup";
import { PortalAccountFooter } from "./PortalAccountFooter";

interface AdminShellProps {
  user: AuthUser;
  children: ReactNode;
}

export function AdminShell({ user, children }: AdminShellProps) {
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [isMobile, setIsMobile] = useState(false);
  const sidebarRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const mq = window.matchMedia("(max-width: 899px)");
    const sync = () => {
      setIsMobile(mq.matches);
      if (!mq.matches) {
        setMobileOpen(false);
      }
    };
    sync();
    mq.addEventListener("change", sync);
    return () => mq.removeEventListener("change", sync);
  }, []);

  useEffect(() => {
    if (!mobileOpen) {
      return;
    }
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setMobileOpen(false);
      }
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [mobileOpen]);

  useEffect(() => {
    const el = sidebarRef.current;
    if (!el) {
      return;
    }
    if (isMobile && !mobileOpen) {
      el.setAttribute("inert", "");
    } else {
      el.removeAttribute("inert");
    }
  }, [isMobile, mobileOpen]);

  const navItems = [
    {
      href: "/admin",
      label: "Tổng quan",
      active: pathname === "/admin",
      icon: "M3 13h8V3H3v10Zm10 8h8V11h-8v10ZM3 21h8v-6H3v6Zm10-18v6h8V3h-8Z",
    },
    {
      href: "/admin/users",
      label: "Người dùng & Phân công",
      active: pathname.startsWith("/admin/users"),
      icon: "M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM23 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75",
    },
    {
      href: "/admin/phi-requests",
      label: "Yêu cầu PHI",
      active: pathname.startsWith("/admin/phi-requests"),
      icon: "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z",
    },
    {
      href: "/admin/ai-jobs",
      label: "Giám sát tác vụ AI",
      active: pathname.startsWith("/admin/ai-jobs"),
      icon: "M12 2v4M12 18v4M4.93 4.93l2.83 2.83M16.24 16.24l2.83 2.83M2 12h4M18 12h4M4.93 19.07l2.83-2.83M16.24 7.76l2.83-2.83",
    },
    {
      href: "/admin/audit-logs",
      label: "Audit Log & Nạp EHR",
      active: pathname.startsWith("/admin/audit-logs"),
      icon: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8l-6-6ZM14 2v6h6M8 13h8M8 17h8M8 9h2",
    },
  ];

  return (
    <div className="portal-shell">
      {isMobile && mobileOpen && (
        <div
          className="portal-backdrop"
          onClick={() => setMobileOpen(false)}
          aria-hidden="true"
        />
      )}

      <aside
        ref={sidebarRef}
        className={`portal-sidebar${mobileOpen ? " is-open" : ""}`}
        aria-label="Điều hướng quản trị"
      >
        <div>
          <div className="portal-sidebar-heading">
            <Link href="/admin" aria-label="Trang chủ quản trị SotaMed">
              <BrandLockup variant="sidebar" />
            </Link>
          </div>

          <nav className="portal-nav" aria-label="Chức năng quản trị">
            {navItems.map((item) => (
              <Link
                key={item.href}
                href={item.href}
                className="admin-nav-link"
                aria-current={item.active ? "page" : undefined}
                onClick={() => setMobileOpen(false)}
              >
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                  <path
                    d={item.icon}
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
                <span>{item.label}</span>
              </Link>
            ))}
          </nav>
        </div>

        <PortalAccountFooter user={user} />
      </aside>

      <div className="portal-main">
        <header className="portal-mobile-topbar">
          <button
            type="button"
            className="admin-menu-button"
            onClick={() => setMobileOpen(true)}
            aria-label="Mở trình đơn quản trị"
          >
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path
                d="M3 12h18M3 6h18M3 18h18"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
              />
            </svg>
          </button>
          <BrandLockup variant="sidebar" />
          <span style={{ width: 44 }} aria-hidden="true" />
        </header>

        <main className="portal-content">{children}</main>
      </div>
    </div>
  );
}
