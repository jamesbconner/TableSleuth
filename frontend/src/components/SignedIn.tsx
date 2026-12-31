import type { ReactNode } from 'react'
import { useSession } from '@/hooks/useSession'
import { SignIn, SignInFrame } from '@/pages/SignIn'
import { isPrivate } from '@/utils/connection'

function Session({ children }: { children: ReactNode }) {
  const { data, isPending } = useSession()
  if (isPending) return null
  // Without an answer, the pages say what is wrong. They have nothing to show either.
  return data?.signed_in === false ? <SignIn /> : children
}

/** Shows the pages only to who has signed in. The API checks that again for every request. */
export function SignedIn({ children }: { children: ReactNode }) {
  // Before anything else: once a password was typed and sent, a refusal comes too late.
  if (!isPrivate(window.location)) {
    return (
      <SignInFrame>
        <p className="mt-4 text-sm text-gray-700 dark:text-gray-300">
          This connection is not encrypted, so others could read your password. Open this address
          with <strong>https://</strong> instead.
        </p>
      </SignInFrame>
    )
  }
  return <Session>{children}</Session>
}
