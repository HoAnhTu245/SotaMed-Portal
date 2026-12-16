"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { AuthUser } from "@/lib/auth";
import { BrandLockup } from "./BrandLockup";
import { PortalAccountFooter } from "./PortalAccountFooter";

interface DoctorShellProps {
  user: AuthUser;
  children: ReactNode;
}

export function DoctorShell({ user, children }: DoctorShellProps) {
  const pathname = usePathname();
  const [collapsed, setCollapsed] = useState(false);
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

  const isPatientsActive =
    pathname === "/patients" ||
    (pathname.startsWith("/patients/") && !pathname.startsWith("/patients/phi-approvals"));
  const isApprovalsActive = pathname.startsWith("/patients/phi-approvals");

  return (
    <div className={`portal-shell${collapsed && !isMobile ? " is-collapsed" : ""}`}>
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
        aria-label="Điều hướng bác sĩ"
      >
        <div>
          <div className="portal-sidebar-heading">
            <Link href="/patients" aria-label="Trang chủ SotaMed">
              <BrandLockup variant="sidebar" compact={collapsed && !isMobile} />
            </Link>
            {!isMobile && (
              <button
                type="button"
                className="doctor-icon-button"
                onClick={() => setCollapsed((prev) => !prev)}
                aria-label={collapsed ? "Mở rộng thanh điều hướng" : "Thu gọn thanh điều hướng"}
                title={collapsed ? "Mở rộng" : "Thu gọn"}
              >
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                  <path
                    d={collapsed ? "M9 6l6 6-6 6" : "M15 6l-6 6 6 6"}
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
              </button>
            )}
          </div>

          <nav className="portal-nav" aria-label="Chức năng lâm sàng">
            <Link
              href="/patients"
              className="doctor-nav-link"
              aria-current={isPatientsActive ? "page" : undefined}
              title="Danh sách người bệnh"
              onClick={() => setMobileOpen(false)}
            >
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <path
                  d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM23 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
              {(!collapsed || isMobile) && <span>Người bệnh</span>}
            </Link>

            <Link
              href="/patients/phi-approvals"
              className="doctor-nav-link"
              aria-current={isApprovalsActive ? "page" : undefined}
              title="Phê duyệt truy cập khẩn cấp"
              onClick={() => setMobileOpen(false)}
            >
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <path
                  d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
              {(!collapsed || isMobile) && <span>Phê duyệt khẩn cấp</span>}
            </Link>
          </nav>
        </div>

        <PortalAccountFooter user={user} collapsed={collapsed && !isMobile} />
      </aside>

      <div className="portal-main">
        <header className="portal-mobile-topbar">
          <button
            type="button"
            className="doctor-icon-button"
            onClick={() => setMobileOpen(true)}
            aria-label="Mở trình đơn điều hướng"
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
