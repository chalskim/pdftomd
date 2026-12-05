import { Routes, Route, Link } from 'react-router-dom'
import ListPage from './pages/ListPage.jsx'
import DetailPage from './pages/DetailPage.jsx'

export default function App() {
  return (
    <div className="app">
      <header className="topbar">
        <Link to="/" className="brand">
          <span className="brand-word">PDF</span>
          <svg className="brand-arrow" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M5 12h13M12 5l7 7-7 7" />
          </svg>
          <span className="brand-word brand-word--accent">MD</span>
        </Link>
        <div className="brand-sub">
          <span>문서 변환 스튜디오</span>
        </div>
      </header>
      <main className="main">
        <Routes>
          <Route path="/" element={<ListPage />} />
          <Route path="/jobs/:id" element={<DetailPage />} />
        </Routes>
      </main>
    </div>
  )
}
