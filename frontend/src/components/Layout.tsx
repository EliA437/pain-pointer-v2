import { NavLink, Navigate, Outlet, useNavigate } from 'react-router-dom'
import { ApiError } from '../api/client'
import { useJobPresence, useLogout, useMe } from '../api/hooks'
import { Logo } from './Logo'

const REPO_URL = 'https://github.com/EliA437/pain-pointer-v2'

export function Layout() {
  const me = useMe()
  const logout = useLogout()
  const navigate = useNavigate()
  useJobPresence(me.data !== undefined && !me.data.demo)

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
          {me.data.demo ? (
            <span className="chip">Demo</span>
          ) : (
            <>
              <span className="user-name">{me.data.name || me.data.email}</span>
              <button
                className="btn btn-sm"
                onClick={() => logout.mutate(undefined, { onSuccess: () => navigate('/login') })}
              >
                Sign out
              </button>
            </>
          )}
        </div>
      </header>
      {me.data.demo && (
        <div className="demo-banner" role="note">
          You're viewing a read-only demo with a snapshot of real data. To run your own analyses,{' '}
          <a href={REPO_URL} target="_blank" rel="noreferrer">clone the repo</a> and add your own API keys.
        </div>
      )}
      <main className="container">
        <Outlet />
      </main>
    </>
  )
}
