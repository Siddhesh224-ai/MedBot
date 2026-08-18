import { useEffect, useState } from 'react'

/**
 * A hash router in fifteen lines. Two screens and an optional id is the whole
 * routing need here, and a dependency for that would be more code to read, not
 * less: "#/doctor/20260817-2034-asha" -> ['doctor', '20260817-2034-asha'].
 */
export function useHashRoute() {
  const read = () => window.location.hash.replace(/^#\/?/, '').split('/').filter(Boolean)
  const [parts, setParts] = useState(read)

  useEffect(() => {
    const onChange = () => setParts(read())
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])

  return [parts, (path) => { window.location.hash = path }]
}
