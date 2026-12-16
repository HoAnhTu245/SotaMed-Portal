import type { Metadata } from "next";
import "../styles/tokens.css";
import "../styles/globals.css";

export const metadata: Metadata = {
  title: "SotaMed Portal — Tổng hợp lâm sàng và quản trị y tế",
  description: "Cổng thông tin tổng hợp lâm sàng và quản trị truy cập SotaMed Portal",
};

const THEME_INIT_SCRIPT = `
(function() {
  try {
    var saved = sessionStorage.getItem("sotamed-theme");
    if (saved === "light" || saved === "dark") {
      document.documentElement.setAttribute("data-theme", saved);
    }
  } catch (e) {}
})();
`;

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="vi" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
      </head>
      <body>{children}</body>
    </html>
  );
}
