# Troubleshooting

Start with the **Status** page. It says which part can't be reached. Messages in the application leave
out what a library said, because that can contain paths or account numbers. The log has it:

    docker compose logs api worker --since 10m

## Starting

| What you see | What to do |
|---|---|
| "required variable TABLESLEUTH_PASSWORD is missing a value" | Put [a password](setup.md#the-password) in `.env`. Compose needs it for every command, also for `down` |
| `api` stops with "use at least 12 characters" | The password is too short |
| "This is not the password", but you are sure | If it has `$` or `#` in it, it needs single quotes in `.env` |
| "The API key is wrong", or "Sign in first" in a program | Send the value of `TABLESLEUTH_API_KEY` in the `X-API-Key` header. After changing it in `.env`, run `docker compose up --detach --wait` |
| "This connection is not encrypted" | Open http://localhost:3101. Anywhere else, TableSleuth needs HTTPS |
| "port is already allocated" | Another program uses that port. Change `FRONTEND_PORT`, `API_PORT`, `POSTGRES_PORT` or `REDIS_PORT` in `.env` |
| `migrate` fails with "password authentication failed" | `POSTGRES_PASSWORD` was changed after the database was created. Use the old one, or [change it in the database](setup.md#the-databases-password) |
| `migrate` fails with "ALLOWED_HOSTS opens the app to other computers" | The database then needs [a password of its own](setup.md#the-databases-password) |
| "Invalid host header" | Add the name in the browser's address to `ALLOWED_HOSTS` |

## AWS and catalogs

| Message | What to do |
|---|---|
| No AWS credentials were found | Set `AWS_CONFIG_DIR` to the folder with your AWS files, and start again |
| The AWS profile doesn't exist | `AWS_PROFILE` needs a name from those files |
| The AWS credentials have expired | Sign in again, for example with `aws sso login`. Nothing has to be started again |
| S3 refused the request. The AWS credentials may have expired | The same. S3 doesn't always give the reason |
| These credentials have no permission for this | Compare the profile's rights with [this policy](aws-permissions.md). Tables under Lake Formation, or with their own KMS key, need more |
| No AWS region is set | Add `client.region` to the catalog, or set `AWS_REGION` |
| The catalog file has a mistake near line … | Check that line of `config/.pyiceberg.yaml`. YAML needs spaces, not tabs |
| Only Glue, REST, S3 Tables and SQLite catalogs are supported | Add the table by its path instead |
| The SQLite file doesn't exist | Its path must be as the containers see it, below `/tables` |

## Tables

| Message | What to do |
|---|---|
| This path is outside the folders that TableSleuth may read | Set `LOCAL_TABLES_DIR`. If the path is one that the table recorded, set [`PATH_MAPPING`](setup.md#tables-on-your-computer) |
| There is no Delta table where the catalog says | The folder was deleted or moved, or has a table of another kind. Correct the location in Glue |
| It was opened without a catalog | The newest metadata file is taken as the current one. If a catalog has the table, add it from there |
| It has more than one newest metadata file | A write failed halfway. Open it through its catalog, or give the path of the right metadata file |
| It has a column of type … | The library that reads the table doesn't know that type yet |
| Delta tables can't be read from a catalog that uses its own AWS role | Use a profile with that role, instead of `client.role-arn` in the catalog file |
| Rows can't be read from a catalog that uses its own AWS role | Use a profile with that role, instead of `client.role-arn` in the catalog file |

## Tasks

| Message | What to do |
|---|---|
| The worker stopped before the task was done | Start the task again. If it happens every time, the worker may have too little memory. Lower `CELERY_CONCURRENCY` or `DUCKDB_MEMORY_LIMIT`, or give Docker more |
| This needs more memory than DUCKDB_MEMORY_LIMIT allows | Raise it, or choose fewer columns |
| Stopped after … seconds | The query took too long. Choose fewer columns, or an older and smaller version |
| Tasks stay on "Waiting" | Look at the worker on the Status page. It runs `CELERY_CONCURRENCY` tasks at a time |

## Something else

[Open an issue](https://github.com/jamesbconner/TableSleuth/issues) with the version from the Status
page, what you did, and the lines from the log. **Remove paths, bucket names and account numbers from
them first,** because issues are public.
