import { Link } from 'react-router-dom'

export function LogoMark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" aria-hidden="true">
      <rect width="48" height="48" rx="6" fill="#CC4F5C" />
      <circle cx="24" cy="24" r="17" fill="#fff" />
      <circle cx="24" cy="24" r="12.5" fill="#CC4F5C" />
      <circle cx="24" cy="24" r="8" fill="#fff" />
      <circle cx="24" cy="24" r="3.6" fill="#CC4F5C" />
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
