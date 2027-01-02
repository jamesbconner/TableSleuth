import type { Task } from '@/api/types'
import type { ProgressTone } from '@/components/ui/ProgressBar'

export const TASK_TYPES: Record<string, string> = {
  test: 'Test task',
  inspect: 'Inspection',
  read_older_versions: 'Older versions',
  list_files: 'File list',
  sample: 'Sample rows',
  sample_file: 'Sample rows of a file',
  profile: 'Column profile',
  profile_file: 'Column profile of a file',
  compare_rows: 'Changed rows',
  speed_test: 'Speed test',
  run_query: 'SQL query',
  check_file: 'Index check of a file',
  find_unused_files: 'Unused files',
}

export const TASK_STATUS: Record<Task['status'], { label: string; tone: ProgressTone }> = {
  pending: { label: 'Waiting', tone: 'neutral' },
  running: { label: 'Running', tone: 'ocean' },
  completed: { label: 'Completed', tone: 'seafoam' },
  failed: { label: 'Failed', tone: 'ember' },
  cancelled: { label: 'Cancelled', tone: 'neutral' },
}
