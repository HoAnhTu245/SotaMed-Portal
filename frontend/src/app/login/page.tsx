"use client";

import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { login } from "@/lib/api";
import { BrandLockup } from "@/components/BrandLockup";
import { ThemeToggle } from "@/components/ThemeToggle";

const DEMO_ACCOUNTS = [
  { username: "bs.hang", label: "Bác sĩ Hằng (Phụ trách toàn bộ)" },
  { username: "bs.trang", label: "Bác sĩ Trang (Nhóm SYN-004 đến SYN-008)" },
  { username: "bs.duc", label: "Bác sĩ Đức (Nhóm SYN-009 đến SYN-010)" },
  { username: "admin", label: "Quản trị viên hệ thống" },
];

export default function LoginPage() {
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const user = await login(username.trim(), password);
      router.replace(user.role === "ADMIN" ? "/admin" : "/patients");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Đăng nhập không thành công. Vui lòng kiểm tra lại tài khoản.",
      );
    } finally {
      setLoading(false);
    }
  }

  function fillDemo(user: string) {
    setUsername(user);
    setPassword("Demo@123");
    setError(null);
  }

  return (
    <main className="min-h-screen grid lg:grid-cols-2" style={{ background: "var(--bg-canvas)" }}>
      <section
        className="p-8 lg:p-14 flex flex-col justify-between"
        style={{
          background: "var(--bg-subtle)",
          borderRight: "1px solid var(--border-subtle)",
        }}
      >
        <div className="flex items-center justify-between gap-4">
          <BrandLockup variant="pill" />
          <ThemeToggle />
        </div>

        <div className="my-10 max-w-xl">
          <h1
            className="text-3xl lg:text-4xl font-extrabold tracking-tight mb-4"
            style={{ color: "var(--text-primary)" }}
          >
            SotaMed Portal
          </h1>
          <p className="text-base leading-relaxed mb-6" style={{ color: "var(--text-secondary)" }}>
            Nền tảng tổng hợp hồ sơ lâm sàng thông minh, kiểm soát truy cập theo phân công điều trị
            và bảo vệ dữ liệu riêng tư của người bệnh trên từng điểm chạm.
          </p>
          <ul className="space-y-3 text-sm" style={{ color: "var(--text-secondary)" }}>
            <li>• Tóm tắt bệnh án có đối chiếu nguồn gốc từng tài liệu lâm sàng</li>
            <li>• Quy trình phê duyệt truy cập khẩn cấp có thời hạn rõ ràng theo giờ Việt Nam</li>
            <li>• Che thông tin định danh ngay trên trình duyệt trước khi đọc đơn thuốc ngoài</li>
          </ul>
        </div>

        <p className="text-xs" style={{ color: "var(--text-muted)" }}>
          SotaMed Portal — Môi trường thử nghiệm dữ liệu tổng hợp
        </p>
      </section>

      <section className="p-6 lg:p-14 flex items-center justify-center">
        <div className="card w-full max-w-md space-y-6">
          <div>
            <h2 className="text-2xl font-bold mb-1">Đăng nhập hệ thống</h2>
            <p className="text-sm" style={{ color: "var(--text-secondary)" }}>
              Sử dụng tài khoản bác sĩ hoặc quản trị viên được cấp phép.
            </p>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor="username" className="block text-sm font-semibold mb-1.5">
                Tên đăng nhập
              </label>
              <input
                id="username"
                name="username"
                type="text"
                autoComplete="username"
                required
                className="field-input"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="Ví dụ: bs.hang"
              />
            </div>

            <div>
              <label htmlFor="password" className="block text-sm font-semibold mb-1.5">
                Mật khẩu
              </label>
              <input
                id="password"
                name="password"
                type="password"
                autoComplete="current-password"
                required
                className="field-input"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Nhập mật khẩu"
              />
            </div>

            {error && (
              <div
                role="alert"
                className="p-3 rounded-lg text-sm font-medium"
                style={{
                  background: "var(--critical-bg)",
                  color: "var(--critical-fg)",
                  border: "1px solid var(--critical-border)",
                }}
              >
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="primary-button w-full"
            >
              {loading ? "Đang xác thực..." : "Đăng nhập"}
            </button>
          </form>

          <div
            className="pt-4"
            style={{ borderTop: "1px solid var(--border-subtle)" }}
          >
            <p className="text-xs font-semibold mb-2" style={{ color: "var(--text-muted)" }}>
              Tài khoản mẫu (mật khẩu mặc định: Demo@123)
            </p>
            <div className="grid grid-cols-1 gap-2">
              {DEMO_ACCOUNTS.map((acc) => (
                <button
                  key={acc.username}
                  type="button"
                  className="secondary-button justify-start text-left text-xs px-3"
                  onClick={() => fillDemo(acc.username)}
                >
                  <span className="font-bold">{acc.username}</span>
                  <span style={{ color: "var(--text-muted)" }}>— {acc.label}</span>
                </button>
              ))}
            </div>
          </div>
        </div>
      </section>
    </main>
  );
}
