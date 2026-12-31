import { useId, useState, type FormEvent, type ReactNode } from 'react'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { PageHeading } from '@/components/ui/PageHeading'
import { useSignIn } from '@/hooks/useSession'

/** The page around it, which people see before they have signed in. */
export function SignInFrame({ children }: { children: ReactNode }) {
  return (
    <main className="flex min-h-screen items-start justify-center bg-gray-50 px-6 pt-[20vh] dark:bg-gray-950">
      <div className="card w-full max-w-sm p-6">
        <PageHeading title="Sign in" className="flex items-center gap-2">
          <img src="/favicon.svg" alt="" className="h-7 w-7" />
          TableSleuth
        </PageHeading>
        {children}
      </div>
    </main>
  )
}

export function SignIn() {
  const id = useId()
  const [password, setPassword] = useState('')
  const signIn = useSignIn()

  function submit(event: FormEvent) {
    event.preventDefault()
    signIn.mutate(password)
  }

  return (
    <SignInFrame>
      <form className="mt-4" onSubmit={submit}>
        <label htmlFor={id} className="block text-sm text-gray-700 dark:text-gray-300">
          Password
        </label>
        <Input
          id={id}
          type="password"
          autoComplete="current-password"
          autoFocus
          required
          className="mt-1 w-full"
          aria-describedby={signIn.isError ? `${id}-error` : undefined}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        <p
          id={`${id}-error`}
          role="alert"
          className="mt-2 min-h-5 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]"
        >
          {signIn.error && `${signIn.error.message}.`}
        </p>
        <Button type="submit" className="mt-2 w-full" disabled={signIn.isPending}>
          Sign in
        </Button>
      </form>
    </SignInFrame>
  )
}
