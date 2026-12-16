import { LogoMark } from "./LogoMark";

interface BrandLockupProps {
  variant?: "sidebar" | "pill";
  compact?: boolean;
}

export function BrandLockup({ variant = "sidebar", compact = false }: BrandLockupProps) {
  if (variant === "sidebar" && compact) {
    return (
      <span className="brand-lockup-sidebar" aria-label="SotaMed">
        <LogoMark size={32} />
      </span>
    );
  }

  return (
    <span className={variant === "pill" ? "brand-lockup-pill" : "brand-lockup-sidebar"}>
      <LogoMark size={28} />
      <span className="brand-lockup-wordmark">SOTAMED</span>
    </span>
  );
}
