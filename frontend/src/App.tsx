import { BrowserRouter, Link, Route, Routes, useLocation } from 'react-router-dom'
import { Gamepad2, Activity } from 'lucide-react'
import { CatalogPage } from './pages/CatalogPage'
import { GameDetailPage } from './pages/GameDetailPage'
import { MonitorPage } from './pages/MonitorPage'

function Layout({ children }: { children: React.ReactNode }) {
  const { pathname } = useLocation()
  const isMonitor = pathname.startsWith('/monitor')

  return (
    <div className="min-h-screen flex flex-col">
      <header className="sticky top-0 z-30 bg-surface-900/90 backdrop-blur-md border-b border-slate-800/80">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
          <Link to="/" className="flex items-center gap-2.5 font-bold text-lg text-white">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-emerald-500 to-teal-600 flex items-center justify-center shadow-lg shadow-emerald-950/50">
              <Gamepad2 className="w-5 h-5 text-white" />
            </div>
            <span>
              Metacritic<span className="text-emerald-400">AI</span>
            </span>
          </Link>

          <nav className="flex items-center gap-2">
            <Link
              to="/"
              className={`px-3.5 py-2 rounded-xl text-sm font-medium transition-colors ${
                !isMonitor
                  ? 'bg-surface-700 text-white'
                  : 'text-slate-400 hover:text-white hover:bg-surface-800'
              }`}
            >
              Каталог игр
            </Link>
            <Link
              to="/monitor"
              className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-sm font-medium transition-colors ${
                isMonitor
                  ? 'bg-surface-700 text-white'
                  : 'text-slate-400 hover:text-white hover:bg-surface-800'
              }`}
            >
              <Activity className="w-4 h-4 text-emerald-400" />
              Live Мониторинг
            </Link>
          </nav>
        </div>
      </header>

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 py-6">{children}</main>
    </div>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <Layout>
        <Routes>
          <Route path="/" element={<CatalogPage />} />
          <Route path="/game/:slug" element={<GameDetailPage />} />
          <Route path="/monitor" element={<MonitorPage />} />
        </Routes>
      </Layout>
    </BrowserRouter>
  )
}
