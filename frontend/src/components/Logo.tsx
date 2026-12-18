import { Link } from 'react-router-dom'

export function Logo({ to = '/' }: { to?: string }) {
  return (
    <Link to={to} className="logo" aria-label="PainPointer home">
      <span>
        Pain<b>Pointer</b>
      </span>
    </Link>
  )
}
