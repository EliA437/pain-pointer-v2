import { Link } from 'react-router-dom'

export function LogoMark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" aria-hidden="true">
      <rect width="48" height="48" rx="6" fill="#2B50C8" />
      <path d="M14 11v26l6.6-5.6 4.1 8.9 4.6-2.1-4.1-8.7H34L14 11Z" fill="#fff" />
      <circle cx="35" cy="13" r="5.5" fill="#F2A272" stroke="#2B50C8" strokeWidth="2" />
    </svg>
  )
}

export function Logo({ to = '/' }: { to?: string }) {
  return (
    <Link to={to} className="logo" aria-label="PainPointer home">
      <LogoMark />
      <span>
        Pain<b>Pointer</b>
      </span>
    </Link>
  )
}
