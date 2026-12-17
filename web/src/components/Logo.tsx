// The Promptempo mark (src/promptempo/brand.py LOGO_SVG): a gauge needle over an arc.
export function Logo({ size = 28 }: { size?: number }) {
  return (
    <svg className="logo" width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <rect width="64" height="64" rx="14" fill="#0e1116" />
      <path d="M14 44 A18 18 0 0 1 50 44" fill="none" stroke="#3987e5" strokeWidth="5" strokeLinecap="round" />
      <path d="M14 44 A18 18 0 0 1 26 27" fill="none" stroke="#1baf7a" strokeWidth="5" strokeLinecap="round" />
      <line x1="32" y1="44" x2="43" y2="30" stroke="#f2f3f5" strokeWidth="4" strokeLinecap="round" />
      <circle cx="32" cy="44" r="4.5" fill="#f2f3f5" />
    </svg>
  );
}
