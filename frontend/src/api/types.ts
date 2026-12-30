// The names the app uses for the API's types. generated.ts is written by `make.py generate-types`.
import type { components } from './generated'

type Schemas = components['schemas']

export type AwsStatus = Schemas['AwsStatus']
export type Catalog = Schemas['CatalogInfo']
export type LibraryTable = Schemas['LibraryTable']
export type TableSource = LibraryTable['source']
export type MaintenanceStatus = Schemas['MaintenanceStatus']
export type SystemStatus = Schemas['SystemStatus']
export type Task = Schemas['TaskSummary']
export type TaskDetail = Schemas['TaskDetail']
export type TaskEvent = Schemas['TaskEvent']
