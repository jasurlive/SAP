import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router'
import type { ReactNode } from 'react'
import '../css/reset.css'
import '../css/theme.css'
import '../css/page.css'
import '../css/ui.css'
import '../css/forms.css'
import '../css/shell.css'
import '../css/erp.css'
import Layout from '../components/Layout'
import { useAuth } from '../lib/auth'
import Login from '../pages/Login'
import Launchpad from '../pages/Launchpad'
import RecordList from '../pages/records/RecordList'
import RecordForm from '../pages/records/RecordForm'
import BuilderHome from '../pages/builder/BuilderHome'
import PageDesigner from '../pages/builder/PageDesigner'
import Users from '../pages/Users'
import Settings from '../pages/Settings'
import NotFound from '../pages/NotFound'

function RequireAuth({ children }: { children: ReactNode }) {
  const { user } = useAuth()
  const location = useLocation()
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />
  return children
}

// the server refuses these anyway; this only keeps non-admins from landing on an empty screen
function RequireAdmin({ children }: { children: ReactNode }) {
  const { isAdmin } = useAuth()
  return isAdmin ? children : <NotFound />
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="login" element={<Login />} />
        <Route
          element={
            <RequireAuth>
              <Layout />
            </RequireAuth>
          }
        >
          <Route index element={<Launchpad />} />
          <Route path="app/:slug" element={<RecordList />} />
          <Route path="app/:slug/new" element={<RecordForm />} />
          <Route path="app/:slug/:id" element={<RecordForm />} />
          <Route path="builder" element={<RequireAdmin><BuilderHome /></RequireAdmin>} />
          <Route path="builder/:slug" element={<RequireAdmin><PageDesigner /></RequireAdmin>} />
          <Route path="users" element={<RequireAdmin><Users /></RequireAdmin>} />
          <Route path="settings" element={<Settings />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
