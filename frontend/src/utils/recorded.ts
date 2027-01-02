import { formatBytes, formatCount, formatTime } from './format'

type Format = (value: number) => string

/** What writers record about a version, in the order to show it. Names are as `plain` has them. */
const KNOWN: [name: string, label: string, format: Format][] = [
  // Iceberg.
  ['addeddatafiles', 'Data files added', formatCount],
  ['deleteddatafiles', 'Data files removed', formatCount],
  ['addedrecords', 'Rows added', formatCount],
  ['deletedrecords', 'Rows removed', formatCount],
  ['addedfilessize', 'Size added', formatBytes],
  ['removedfilessize', 'Size removed', formatBytes],
  ['addeddeletefiles', 'Delete files added', formatCount],
  ['removeddeletefiles', 'Delete files removed', formatCount],
  ['addeddvs', 'Deletion vectors added', formatCount],
  ['removeddvs', 'Deletion vectors removed', formatCount],
  ['addedpositiondeletes', 'Position deletes added', formatCount],
  ['removedpositiondeletes', 'Position deletes removed', formatCount],
  ['addedequalitydeletes', 'Equality deletes added', formatCount],
  ['removedequalitydeletes', 'Equality deletes removed', formatCount],
  ['changedpartitioncount', 'Partitions changed', formatCount],
  // Delta.
  ['numfiles', 'Data files added', formatCount],
  ['numaddedfiles', 'Data files added', formatCount],
  ['numremovedfiles', 'Data files removed', formatCount],
  ['numoutputrows', 'Rows written', formatCount],
  ['numaddedrows', 'Rows added', formatCount],
  ['numinsertedrows', 'Rows inserted', formatCount],
  ['numtargetrowsinserted', 'Rows inserted', formatCount],
  ['numupdatedrows', 'Rows updated', formatCount],
  ['numtargetrowsupdated', 'Rows updated', formatCount],
  ['numdeletedrows', 'Rows deleted', formatCount],
  ['numtargetrowsdeleted', 'Rows deleted', formatCount],
  ['numcopiedrows', 'Rows copied without a change', formatCount],
  ['numtargetrowscopied', 'Rows copied without a change', formatCount],
  ['numoutputbytes', 'Size written', formatBytes],
  ['numaddedbytes', 'Size added', formatBytes],
  ['numremovedbytes', 'Size removed', formatBytes],
  ['numdeletionvectorsadded', 'Deletion vectors added', formatCount],
  ['numdeletionvectorsremoved', 'Deletion vectors removed', formatCount],
  ['numdeletionvectorsupdated', 'Deletion vectors changed', formatCount],
  ['executiontimems', 'Time it took', formatTime],
]

/** Engines spell the same name as `added-records`, `numAddedFiles` or `num_added_files`. */
function plain(name: string): string {
  return name.replace(/[-_]/g, '').toLowerCase()
}

interface Recorded {
  /** What the version changed, in words. */
  changes: [label: string, value: string][]
  /** Everything else, as it was recorded. */
  others: [name: string, value: string][]
}

/** Puts names that people know in place of those that are known. */
export function readRecorded(recorded: Record<string, string>): Recorded {
  const left = new Map(Object.entries(recorded))
  const changes: Recorded['changes'] = []
  for (const [wanted, label, format] of KNOWN) {
    for (const [name, value] of left) {
      if (plain(name) !== wanted || !/^\d{1,15}$/.test(value)) continue
      changes.push([label, format(Number(value))])
      left.delete(name)
    }
  }
  return { changes, others: [...left] }
}
