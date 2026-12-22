import { lazy, StrictMode, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { isLetterHash } from './gift/letter'

// the letter and delete pages are code of their own, loaded only by those who open them
const LetterView = lazy(() => import('./components/LetterView').then((m) => ({ default: m.LetterView })))
const ForgetView = lazy(() => import('./components/ForgetView').then((m) => ({ default: m.ForgetView })))

// a letter link opens the letter, a delete link the delete page; anything else opens the site
const page = () => (isLetterHash() ? 'letter' : location.hash.startsWith('#forget=') ? 'forget' : 'site')
const current = page()
window.addEventListener('hashchange', () => page() !== current && location.reload())

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Suspense fallback={<div className="min-h-screen" />}>{current === 'letter' ? <LetterView /> : current === 'forget' ? <ForgetView /> : <App />}</Suspense>
  </StrictMode>,
)
