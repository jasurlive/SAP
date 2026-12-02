import { useState } from 'react'
import { Outlet, useLocation } from 'react-router'
import { FiMenu } from 'react-icons/fi'
import Sidebar from './Sidebar'
import ErrorBoundary from './ErrorBoundary'
import { APP_NAME } from '../lib/config'

// every signed-in route renders inside this: sidebar + page area
export default function Layout() {
  const { pathname } = useLocation()
  const [drawer, setDrawer] = useState(false)
  const [lastPath, setLastPath] = useState(pathname)
  // close the phone drawer after navigating (state adjusted while rendering, no effect needed)
  if (lastPath !== pathname) {
    setLastPath(pathname)
    setDrawer(false)
  }

  return (
    <div className="shell">
      <header className="shell-topbar">
        <button type="button" className="ui-icon-btn" onClick={() => setDrawer(true)} aria-label="Open menu">
          <FiMenu />
        </button>
        <span className="shell-brand-name">{APP_NAME}</span>
      </header>

      <Sidebar open={drawer} onClose={() => setDrawer(false)} />

      <main className="shell-main">
        {/* key resets the error when you navigate to another page */}
        <ErrorBoundary key={pathname}>
          <Outlet />
        </ErrorBoundary>
      </main>
    </div>
  )
}
