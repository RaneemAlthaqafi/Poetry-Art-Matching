import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { ForgetView } from './components/ForgetView'
import { LetterView } from './components/LetterView'
import { isLetterHash } from './gift/letter'

// a letter link opens the letter, a delete link the delete page; anything else opens the site
const page = () => (isLetterHash() ? 'letter' : location.hash.startsWith('#forget=') ? 'forget' : 'site')
const current = page()
window.addEventListener('hashchange', () => page() !== current && location.reload())

createRoot(document.getElementById('root')!).render(
  <StrictMode>{current === 'letter' ? <LetterView /> : current === 'forget' ? <ForgetView /> : <App />}</StrictMode>,
)
