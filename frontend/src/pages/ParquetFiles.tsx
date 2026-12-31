import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { FileDetails } from '@/components/ParquetFile'
import { FileProfile } from '@/components/FileProfile'
import { FileSample } from '@/components/FileSample'
import { FileSkipping } from '@/components/FileSkipping'
import { FolderList } from '@/components/ParquetFolder'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { TextLink } from '@/components/ui/TextLink'
import { useParquet } from '@/hooks/useParquet'
import { parentOf, parquetLink } from '@/utils/parquetLink'
import { PageHeading } from '@/components/ui/PageHeading'

const NOTE = 'text-sm text-gray-600 dark:text-gray-400'

function OpenForm({ path }: { path: string }) {
  const [text, setText] = useState(path)
  const navigate = useNavigate()

  function submit(event: FormEvent) {
    event.preventDefault()
    void navigate(parquetLink(text.trim()))
  }

  return (
    <form className="mt-3 flex flex-wrap gap-2" onSubmit={submit}>
      <Input
        aria-label="Path of a file or folder"
        aria-describedby="path-help"
        placeholder="s3://bucket/folder/file.parquet"
        className="min-w-0 flex-1 basis-64 font-mono"
        spellCheck={false}
        autoComplete="off"
        maxLength={2000}
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      <Button type="submit" disabled={!text.trim()}>
        Open
      </Button>
      {!path && (
        <p id="path-help" className={`basis-full ${NOTE}`}>
          A Parquet file, or a folder to choose one from. A local path must be inside your tables
          folder. The files of a table also open from its Files tab, and Hive tables from{' '}
          <TextLink to="/tables/add">their catalog</TextLink>.
        </p>
      )}
    </form>
  )
}

function Found() {
  const { path, group, owner, found, error, chooseGroup } = useParquet()
  const parent = parentOf(path)
  return (
    <>
      <p className={`mt-4 flex flex-wrap gap-x-4 gap-y-1 ${NOTE}`}>
        {parent && <TextLink to={parquetLink(parent, owner)}>Open the folder it is in</TextLink>}
        {owner.table && <TextLink to={`/tables/${owner.table}/files`}>Back to the table</TextLink>}
      </p>
      {error && (
        <p role="alert" className="mt-4 text-sm text-gray-900 dark:text-gray-100">
          {error.message}.
        </p>
      )}
      {!error && !found && <p className={`mt-4 ${NOTE}`}>Loading…</p>}
      {!error && found?.kind === 'folder' && <FolderList folder={found} owner={owner} />}
      {!error && found?.kind === 'file' && (
        <>
          <FileDetails file={found} group={group} onChooseGroup={chooseGroup} />
          {found.rows > 0 && <FileSkipping key={`skip ${path}`} file={found} owner={owner} />}
          <FileProfile key={`profile ${path}`} file={found} owner={owner} />
          <FileSample key={path} path={path} owner={owner} />
        </>
      )}
    </>
  )
}

export default function ParquetFiles() {
  const { path } = useParquet()
  return (
    <>
      <PageHeading title="Parquet files">Parquet files</PageHeading>
      {/* A new form for each path, so that it shows the one that is open. */}
      <OpenForm key={path} path={path} />
      {path && <Found />}
    </>
  )
}
