import React from 'react'
import { createRoot } from 'react-dom/client'
import { AuthProvider } from 'react-oidc-context'
import App from './App'
import './styles.css'

const authority = import.meta.env.VITE_OIDC_AUTHORITY
const clientId = import.meta.env.VITE_OIDC_CLIENT_ID
const audience = import.meta.env.VITE_OIDC_AUDIENCE

function Root() {
  if (!authority || !clientId) {
    return <div className="configure"><h1>SEO Fixer portal</h1><p>Set VITE_OIDC_AUTHORITY, VITE_OIDC_CLIENT_ID and VITE_OIDC_AUDIENCE before signing in. No demo authentication bypass is enabled.</p></div>
  }
  const settings = {
    authority, client_id: clientId,
    redirect_uri: window.location.origin,
    response_type: 'code', scope: 'openid profile email',
    extraQueryParams: audience ? { audience } : undefined,
    onSigninCallback: () => window.history.replaceState({}, document.title, window.location.pathname),
  }
  return <AuthProvider {...settings}><App /></AuthProvider>
}
createRoot(document.getElementById('root')).render(<React.StrictMode><Root /></React.StrictMode>)
