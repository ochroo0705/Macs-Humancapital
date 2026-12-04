// The MACS Human Capital mark: an H made of two people who meet halfway (source: docs/brand/logo-mark.svg).
// "tile" is the navy rounded square, for light surfaces; "bar" has no tile, for the dark top bar.
// Decorative: the brand name is always written next to it, so it is hidden from screen readers.
export function LogoMark({ variant, size, className }: { variant: "tile" | "bar"; size: number; className?: string }) {
  const left = "#ffffff";
  const right = "#e74c3c";
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} aria-hidden="true" focusable="false" className={className}>
      {variant === "tile" && <rect width="64" height="64" rx="14" fill="#2c3e50" />}
      <circle cx="21" cy="15" r="6" fill={left} />
      <circle cx="43" cy="15" r="6" fill={right} />
      <rect x="17" y="24" width="9" height="28" rx="4.5" fill={left} />
      <rect x="38" y="24" width="9" height="28" rx="4.5" fill={right} />
      <rect x="22" y="29.5" width="10" height="6" fill={left} />
      <rect x="32" y="29.5" width="10" height="6" fill={right} />
    </svg>
  );
}
