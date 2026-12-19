export default function Logo({ size = 30 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="8" fill="#0b1020" stroke="#263059" />
      <circle cx="16" cy="14" r="6" fill="none" stroke="#6ee7c8" strokeWidth="2.4" />
      <path d="M6 26c2-5 5-7 10-7s8 2 10 7" fill="none" stroke="#8b7bff" strokeWidth="2.4" strokeLinecap="round" />
    </svg>
  );
}
