export function LogoMark({ size = 32 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 36 36"
      fill="none"
      aria-hidden="true"
    >
      <rect x="2" y="2" width="32" height="32" rx="9" fill="var(--brand-primary)" />
      <path
        d="M18 9.5V26.5M9.5 18H26.5"
        stroke="var(--brand-contrast)"
        strokeWidth="3.5"
        strokeLinecap="round"
      />
    </svg>
  );
}
