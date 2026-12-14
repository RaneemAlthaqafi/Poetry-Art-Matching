import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { LetterView } from './components/LetterView'
import { isLetterHash } from './gift/letter'

// a letter link opens the letter; anything else opens the site
const letter = isLetterHash()
window.addEventListener('hashchange', () => isLetterHash() !== letter && location.reload())

createRoot(document.getElementById('root')!).render(<StrictMode>{letter ? <LetterView /> : <App />}</StrictMode>)
