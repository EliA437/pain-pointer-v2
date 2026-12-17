import { NavLink, Navigate, Outlet, useNavigate } from 'react-router-dom'
import { ApiError } from '../api/client'
import { useLogout, useMe } from '../api/hooks'
import { Logo } from './Logo'

export function Layout() {
  const me = useMe()
  const logout = useLogout()
  const navigate = useNavigate()

  if (me.isPending) return <div className="loading"><div className="spinner" role="status" aria-label="Loading" /></div>
  if (me.error instanceof ApiError && me.error.status === 401) return <Navigate to="/login" replace />
  if (me.error || !me.data) {
    return (
      <div className="center-page">
        <div className="alert">Could not reach the PainPointer API. Is the backend running?</div>
      </div>
    )
  }

  return (
    <>
      <header className="app-header">
        <div className="header-left">
          <Logo />
          <nav>
            <NavLink to="/" end className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>
              Niches
            </NavLink>
          </nav>
        </div>
        <div className="header-right">
          <span className="user-name">{me.data.name || me.data.email}</span>
          <button
            className="btn btn-sm"
            onClick={() => logout.mutate(undefined, { onSuccess: () => navigate('/login') })}
          >
            Sign out
          </button>
        </div>
      </header>
      <main className="container">
        <Outlet />
      </main>
    </>
  )
}
