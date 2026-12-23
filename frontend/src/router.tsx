import { useSyncExternalStore, type AnchorHTMLAttributes, type MouseEvent } from 'react'

/**
 * Two places, one page: the site ("/") and the public dedications ("/ihdaat", "/ihdaat/<id>").
 * Moving between them keeps the page alive, so the poem and painting someone was looking at are
 * still there when they come back.
 */
export const WALL = '/ihdaat'
/** Asked by the wordmark on any page: the site goes back to its first screen. */
export const HOME_EVENT = 'muallaqa:home'
export const goHome = () => window.dispatchEvent(new Event(HOME_EVENT))

const listeners = new Set<() => void>()
const emit = () => listeners.forEach((f) => f())
window.addEventListener('popstate', emit)
window.addEventListener('hashchange', emit) // a delete link opened over the same dedication

export function navigate(to: string, replace = false) {
  if (to === location.pathname + location.search) return
  history[replace ? 'replaceState' : 'pushState'](null, '', to)
  emit()
}

export function usePath() {
  return useSyncExternalStore(
    (f) => {
      listeners.add(f)
      return () => listeners.delete(f)
    },
    () => location.pathname + location.search + location.hash,
  )
}

/** An ordinary link (opens in a new tab with the usual keys) that moves without reloading. */
export function Link({ to, onClick, ...rest }: { to: string } & AnchorHTMLAttributes<HTMLAnchorElement>) {
  const go = (e: MouseEvent<HTMLAnchorElement>) => {
    onClick?.(e)
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
    e.preventDefault()
    navigate(to)
  }
  return <a href={to} onClick={go} {...rest} />
}
