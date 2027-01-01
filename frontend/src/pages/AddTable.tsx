import { useState, type FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { CatalogBrowser } from '@/components/CatalogBrowser'
import { TablePreview } from '@/components/TablePreview'
import { TablesBelow } from '@/components/TablesBelow'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { useForgetTablesBelow } from '@/hooks/useConnections'
import { useAddTable } from '@/hooks/useLibrary'
import { belowLink } from '@/utils/belowLink'
import { PageHeading } from '@/components/ui/PageHeading'

const HEADING = 'text-sm font-medium text-gray-900 dark:text-gray-100'

function PathForm() {
  const [params] = useSearchParams()
  const [path, setPath] = useState(params.get('under') ?? '')
  const [shown, setShown] = useState({ path: '', times: 0 })
  const add = useAddTable()
  const navigate = useNavigate()
  const forget = useForgetTablesBelow()

  function submit(event: FormEvent) {
    event.preventDefault()
    add.mutate(
      { kind: 'path', path: path.trim() },
      { onSuccess: (table) => navigate(`/tables/${table.id}`) },
    )
  }

  function find() {
    setShown({ path: '', times: 0 })
    void forget(path.trim())
    void navigate(belowLink(path.trim()))
  }

  return (
    <>
      <form className="card mt-3 px-4 py-3" onSubmit={submit}>
        <div className="flex flex-wrap gap-2">
          <Input
            aria-label="Path of the table"
            aria-describedby="path-help"
            placeholder="s3://bucket/folder/table"
            className="min-w-0 flex-1 basis-64 font-mono"
            spellCheck={false}
            autoComplete="off"
            maxLength={2000}
            value={path}
            onChange={(event) => {
              setPath(event.target.value)
              setShown({ path: '', times: 0 })
            }}
          />
          <Button type="submit" disabled={!path.trim() || add.isPending}>
            {add.isPending ? 'Checking…' : 'Add'}
          </Button>
          <Button
            variant="quiet"
            disabled={!path.trim()}
            onClick={() => setShown(({ times }) => ({ path: path.trim(), times: times + 1 }))}
          >
            Show details
          </Button>
          <Button variant="quiet" disabled={!path.trim()} onClick={find}>
            Find tables
          </Button>
        </div>
        <p id="path-help" className="mt-2 text-xs text-gray-600 dark:text-gray-400">
          The folder of an Iceberg or Delta table, or an Iceberg metadata file. <b>Find tables</b>{' '}
          lists every table in a folder and the folders in it. A local path must be inside your
          tables folder.
        </p>
        {add.error && (
          <p
            role="alert"
            className="mt-2 text-sm text-[var(--color-ember-800)] dark:text-[var(--color-ember-200)]"
          >
            {add.error.message}.
          </p>
        )}
      </form>
      {shown.path && (
        // A new one each time, so that one that failed is tried again.
        <TablePreview key={shown.times} source={{ kind: 'path', path: shown.path }} />
      )}
      {!shown.path && <TablesBelow />}
    </>
  )
}

export default function AddTable() {
  return (
    <>
      <PageHeading title="Add a table">Add a table</PageHeading>
      <p className="mt-1 text-sm text-gray-600 dark:text-gray-400">
        Choose a table to see what it is before you add it. TableSleuth never changes one.
      </p>
      <h2 className={`${HEADING} mt-6`}>From a catalog</h2>
      <CatalogBrowser />
      <h2 className={`${HEADING} mt-6`}>From a path</h2>
      <PathForm />
    </>
  )
}
