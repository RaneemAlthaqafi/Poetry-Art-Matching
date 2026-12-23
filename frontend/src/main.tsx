import { lazy, StrictMode, Suspense, useLayoutEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { isLetterHash } from './gift/letter'
import { usePath, WALL } from './router'

// the letter, delete and dedications pages are code of their own, loaded only by those who open them
const LetterView = lazy(() => import('./components/LetterView').then((m) => ({ default: m.LetterView })))
const ForgetView = lazy(() => import('./components/ForgetView').then((m) => ({ default: m.ForgetView })))
const WallView = lazy(() => import('./components/WallView').then((m) => ({ default: m.WallView })))

// a letter link opens the letter, a delete link the delete page; anything else opens the site
const page = () => (isLetterHash() ? 'letter' : location.hash.startsWith('#forget=') ? 'forget' : 'site')
const current = page()
window.addEventListener('hashchange', () => page() !== current && location.reload())

/** The site and the public dedications share one page: going to the dedications and back keeps the
 *  poem and painting where they were (the site stays mounted, hidden and silent, meanwhile). */
function Site() {
  usePath()
  const onWall = location.pathname === WALL || location.pathname.startsWith(WALL + '/')
  const [siteOpened, setSiteOpened] = useState(!onWall)
  if (!onWall && !siteOpened) setSiteOpened(true)
  // each place keeps its own scroll position
  const scroll = useRef({ site: 0, wall: 0 })
  const was = useRef(onWall)
  if (was.current !== onWall) {
    scroll.current[was.current ? 'wall' : 'site'] = window.scrollY
    was.current = onWall
  }
  useLayoutEffect(() => {
    window.scrollTo(0, onWall ? 0 : scroll.current.site)
  }, [onWall])
  return (
    <>
      {siteOpened && (
        <div hidden={onWall}>
          <App active={!onWall} />
        </div>
      )}
      {onWall && <WallView />}
    </>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Suspense fallback={<div className="min-h-screen" />}>{current === 'letter' ? <LetterView /> : current === 'forget' ? <ForgetView /> : <Site />}</Suspense>
  </StrictMode>,
)
