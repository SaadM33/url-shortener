import { Eye } from 'lucide-react'
import { Link } from 'react-router'

import { buttonClass } from './ui/buttonClass'

export function DemoBanner() {
  return (
    <div role="status" className="mb-6 flex flex-wrap items-center gap-3 rounded-xl border border-indigo-300 bg-indigo-50 px-4 py-3 text-sm text-indigo-900 dark:border-indigo-500/30 dark:bg-indigo-500/10 dark:text-indigo-200">
      <Eye className="size-5 shrink-0" aria-hidden />
      <p className="min-w-0 flex-1">You're in the shared demo. Everyone sees the same links, so don't add anything private. It gets reset regularly. Create an account to get your own.</p>
      <Link to="/register" className={buttonClass('secondary', 'sm')}>
        Sign up
      </Link>
    </div>
  )
}
