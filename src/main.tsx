import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import { WorkspaceProvider } from './state/workspace'
import { AuthGate } from './components/layout/AuthGate'
import './index.css'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter>
      <AuthGate>
        <WorkspaceProvider>
          <App />
        </WorkspaceProvider>
      </AuthGate>
    </BrowserRouter>
  </React.StrictMode>,
)
