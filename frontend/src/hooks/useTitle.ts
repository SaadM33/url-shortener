import { useEffect } from 'react'

export function useTitle(title: string) {
  useEffect(() => {
    document.title = title ? `${title} · Hashly` : 'Hashly'
  }, [title])
}
