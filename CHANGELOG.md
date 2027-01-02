# Changelog

All notable changes to this project will be documented in this file.

## [Unreleased]

## [1.0.21] - 2027-01-02

### Added

- **Findings** about small files, deletes and old snapshots of an Iceberg table in Glue also have the command for
  Athena, and say how it differs from the one for Spark. The CSV file has it in a column of its own

## [1.0.20] - 2027-01-02

### Added

- **Compare** finds the rows that changed between two versions: how many were added and removed, and some of each. With
  columns that identify a row, also which rows changed, and their values before and after. It only reads the files that
  differ where that is enough, and says first how much that is

## [1.0.19] - 2027-01-02

### Added

- **Finding:** columns without smallest and largest value. When the metadata doesn't have these, a search by the column
  has to open every file. Iceberg keeps these for the first 100 columns unless a table says otherwise, and Delta for 32
- **Finding:** too many manifests for what an Iceberg table has, with the command that rewrites them
- Limits for both under **Settings**

## [1.0.18] - 2027-01-02

### Added

- **Overview** of an Iceberg table: how many files only other snapshots than the current one have, their size, and how
  many of them expiring old snapshots would delete now. The finding **Many old snapshots** says it too

## [1.0.17] - 2027-01-02

### Added

- **Schema:** how many data files a search for one value of a column has to open, and how much of the data that is.
  This shows which columns are fast to search, and which ones the table could be sorted or partitioned by
- The size of each column of an Iceberg table

### Changed

- Stored lists of files are dropped with this version. The next inspection reads them again

## [1.0.16] - 2027-01-01

This also has everything from 1.0.11 to 1.0.15, which were not released.

### Added

- **History** opens a version with **Details**: the engine that wrote it, what it added and removed, and everything
  else that its writer recorded, such as the id of the query
- The deleted rows that a version still stores, with their share of all rows, in the history, in comparisons and in
  speed tests. Iceberg tables only say how many there can be at most, and nothing when they have equality deletes
- **Schema:** the columns of any version, and the field ids of Iceberg tables and of Delta tables with column mapping
- **Files:** how many there are of each size. A click lists only those
- **Overview of a Delta table:** the files that only old versions use with their size, how many of them `VACUUM` would
  delete now, and the commits since the last checkpoint. These are shown also when they are no problem
- Three more **speed tests**: counting the different values of a column, finding its smallest, largest and average value,
  and your own query. The last one needs the SQL page to be turned on, and has the same rules
- **Samples:** choose 10, 100 or 1,000 rows, and which columns to read
- **Inside a Parquet file:** a drawing of its row groups, indexes and footer where they really are, and of the
  columns in a row group
- **Details of a Parquet column:** whether it can have nulls, its definition and repetition levels with what they mean,
  and where its dictionary, data and indexes start
- How much smaller compression made each column of a Parquet file

### Changed

- The new page **Settings** has the limits for findings, and the download with the database and your settings. The
  limits were a page that the dashboard linked to, and the download was on the Status page
- The connections on the **Status** page are grouped by place: AWS, local and REST. Each place starts with what its
  catalogs rely on, such as the AWS credentials. **Add a table** lists the catalogs in the same order
- Both say which word is the name of a catalog, and which is its type. Under **Add a table**, the lists of namespaces
  and tables have headings

### Fixed

- Numbers in a table's metadata that are far too long are treated as unknown everywhere

## [1.0.10] - 2027-01-01

This also has everything from 1.0.6 to 1.0.9, which were not released.

### Added

- Delta tables in Glue are listed with the Iceberg ones, and are added in the same way. Until now, they could
  only be added by their path. The commands that findings suggest name them as Spark does
- **Find tables** lists the Iceberg and Delta tables in a folder and in all folders in it, on your computer or
  on S3. They can be looked at, and added one by one or all at once. Those that the library has already are
  marked, also when they were added from a catalog
- The **Dashboard** starts with the number of tables, open findings, table changes in the past 7 days and tables
  that were not checked. Each number leads to its list
- The **Dashboard** says which connections are set up, AWS, local and REST, and whether they work. **Status** shows
  whether the folder with local tables can be read
- The changes on the dashboard can be filtered by table, and you choose how many are shown
- The new page **Findings** has a row for each table with open findings. It opens to show them. They are no longer on
  the dashboard
- The **Tables** page can be sorted by every column except the state, and has a new column with the open findings.
  It remembers the order
- **Tasks** can be filtered by kind and state, and has pages. Until now, only the newest 50 could be seen

### Changed

- Earlier results are rows that open when they are clicked: speed tests, profiles of tables and Parquet files, and
  dismissed and resolved findings. Only the newest speed test and profile are shown in full
- High findings are orange and medium ones are yellow. Before, both had the same color
- Tasks that are completed or cancelled take one line. **Show log** shows the rest
- In the API, `GET /catalogs/{name}/tables` gives each table's format with its name
- In the API, the changes are at `GET /changes`. `GET /dashboard` no longer has `findings` and `changes`
- The API has two new addresses: `GET /tasks/search` and `GET /local-folders`

### Fixed

- **Sample**, **Profile** and **Files** let you choose the version. Before, **Choose another** led to the history, which
  had no way back to the sample or the profile. The history links to the sample of each version now
- A table whose metadata states an impossible number of rows, files or bytes can be inspected. The number is unknown

## [1.0.5] - 2027-01-01

This also has everything from 1.0.1 to 1.0.4, which were not released.

### Added

- **Save as CSV** for a table's history, the files of a version, column profiles and speed tests. The files
  hold exact numbers, and everything that the filters let through, not only the page that is shown (#129)
- The Status page has a download with the database and your settings in one ZIP file. Passwords, keys and
  catalog logins are left out, and the file says which. `make.py restore` reads it (#129)
- Adding a table shows what it is first: its format, rows, size, last change and columns. Choose its name in a
  catalog, or **Show details** for a path (#128)
- The Parquet page shows all Parquet files below a path, also those in folders further down. A file leads back
  to the list it was chosen from (#130)
- Unused files of Delta tables: those that the table's log doesn't name, such as what a failed write left
  behind. Until now, only files that the log has as removed were found (#67)
- Speed tests can measure each version 5, 10 or 20 times (#49)
- Every kind of task writes its steps, what it found and how long it took to its log (#125)
- Links to the project on GitHub, TableSleuth.com and the API documentation on every page (#126, #127)
- The Tables page shows each catalog with its kind, also on a small screen. It says which tables name a
  catalog that `.pyiceberg.yaml` no longer has, for example because it was renamed, and can move them to the
  new name. Everything known about them is kept (#131)

### Changed

- In the API, `GET /tables/{id}/snapshots/{id}/files` gives up to 10,000 files at once. It was 500
- The filter for the tables of a namespace is in the address, and is still there when you come back
- A speed test calls one version faster when chance would show such a difference in fewer than 1 of 100
  tests. With 5 runs, that is the same as before. With more, one slow run no longer hides a difference
- The finding about Delta files that only old versions need is now called "Files of old versions"
- In the API, `runs` of `GET /tables/{id}/speed-tests` is now the list of numbers to choose from

### Fixed

- The progress bar of a completed task is full, also for tasks from before this version (#125)

## [1.0.0] - 2026-12-31

TableSleuth is now a web application that runs in Docker. It was built anew: it remembers what it
inspected, reads tables in the background, and turns what it finds into findings with advice. The
[README](https://github.com/jamesbconner/TableSleuth/blob/v1.0.0/README.md) has a quickstart.

**Coming from 0.6:** nothing is carried over, because 0.6 kept no history. Your `.pyiceberg.yaml` works as
it is, in the `config` folder. `tablesleuth.toml` is no longer read. 1.0 needs a password,
`TABLESLEUTH_PASSWORD` in `.env`, and asks for it before it shows anything. What 1.0 doesn't have is
under "Removed".

### Added

- Docker images for Intel and ARM
- Docker Compose setup with the API, background worker, PostgreSQL, Redis and React app, and a page
  showing whether they are connected
- Read-only access to local folders and S3, including tables that were written on another machine
- A library of tables, added one by one or a whole namespace at a time from a catalog, or by path
- A compatibility report that says whether a table can be read, and why not
- The state of AWS's maintenance for tables in S3 Tables, with the reason when it fails
- Inspections of Iceberg and Delta tables in the background, which keep their snapshots, schemas and
  file lists, and a history of every table that also has the snapshots it has dropped
- The files of any snapshot or version, sorted and filtered by partition, size and kind
- The columns of a table and how they changed, with the version that has each change first
- A comparison of any two versions: totals, schema, and the files added, removed or with other deletes
- Parquet files, opened by path, from a folder, from a table or from a Hive table in Glue: row groups,
  and each column with its type, limits, nulls, size, compression and encodings
- Up to 100 rows of any version of a table, without the deleted ones, or of a Parquet file, read by
  DuckDB only when asked for and kept for an hour
- For Parquet files: page indexes, bloom filters, which parts can be skipped for a value, the fields of
  variants that have their own columns, and the area that shapes cover
- Speed tests: the same query on two versions of a table, several times each, with the files, data and
  requests that it needed
- Profiles of the columns you choose, for any version of a table or a Parquet file: nulls, different
  values, limits, average, quartiles, spread and the most common values, kept for a week
- Findings for every table: small files, partitions that are too small or uneven, and deleted rows that
  build up. Each shows its numbers, its limit and a command to copy, resolves itself when an inspection
  no longer sees it, and can be dismissed
- Findings for Iceberg tables: equality deletes, many old snapshots, outdated statistics files, and
  maintenance by AWS that fails or is turned off
- Findings for Delta tables: unused files with their size, a long log since the last checkpoint,
  clustering or Z-order that has worn off, and changes that copy many rows
- A dashboard as the first page: the open findings of all tables, tables that were not checked, what
  inspections noticed lately, and running tasks
- Limits that decide when something counts as a finding, which can be changed for all tables
- Branches and tags with how long they are kept, partitioning, sort order and table properties
- Connections to Glue, S3 Tables, REST and SQLite catalogs, with their state on the Status page
- Charts of how the size, rows and files of a table developed
- Unused files of Iceberg tables, with their size, when it is certain that nothing uses them
- What Iceberg version 3 would change for a table, and which engines can use it
- A page that runs one `SELECT` on tables from the library, off by default (`SQL_CONSOLE`)
- Findings of a table can be saved as a CSV file
- Commands to back up and restore the database
- The pages only load what TableSleuth serves itself, and the containers run with fewer rights
- Opening the app to other computers needs a database password of your own
- Records of finished tasks are removed after 90 days (`TASKS_KEPT_DAYS`)
- Signing in with a password (`TABLESLEUTH_PASSWORD`), without which nothing starts. Anywhere but on your
  own computer, only over HTTPS
- Optional API key for programs (`TABLESLEUTH_API_KEY`)
- Background tasks with live progress, a log and cancelling, and a Tasks page
- Iceberg and Delta test tables written by Spark, with expected answers
- CodeQL and Socket Security checks
- Documentation: a quickstart with test tables, setup, features, troubleshooting and architecture

### Removed

- Terminal interface, command line, FastAPI and Next.js web interface, and GizmoSQL profiling. All
  remain on the `release/0.6` branch.
- Publishing to PyPI. 0.6.1 is the last published version.
- AWS CDK deployment of the 0.6 server
- Iceberg metadata rewriting, which DuckDB 2 no longer needs

## [0.6.0] - 2026-02-23

### Added

- **Browser-Based Web UI** - New `tablesleuth web` command launches a FastAPI + Next.js interface
  - Full Parquet, Iceberg, Delta Lake, and GizmoSQL analysis in the browser
  - Optional install: `pip install tablesleuth[web]`; requires `fastapi`, `uvicorn[standard]`, `python-multipart`, `fastavro`
  - Pre-built Next.js static export bundled in the wheel via Hatchling force-include (no Node.js needed for end users)
  - Configurable host/port and optional auto-browser-open; CORS origins configurable via `TABLESLEUTH_CORS_ORIGINS`
  - `TABLESLEUTH_WEB_UI_DIR` env var overrides static file path for custom deployments

- **FastAPI REST Backend** (`src/tablesleuth/api/`)
  - `main.py` — FastAPI app with CORS, exception handlers, health endpoint (`/api/health`), and static file mount
  - `routers/parquet.py` — Parquet file inspection endpoints
  - `routers/iceberg.py` — Iceberg snapshot browsing and comparison endpoints; snapshot IDs serialized as strings to prevent JavaScript integer precision loss
  - `routers/delta.py` — Delta Lake version history and forensics endpoints
  - `routers/config.py` — Configuration read and validation endpoints; includes `.pyiceberg.yaml` upload support
  - `routers/gizmosql.py` — Column profiling and `/gizmosql/compare` snapshot comparison endpoint

- **GizmoSQL Snapshot Comparison** (`/gizmosql/compare`)
  - Side-by-side Iceberg snapshot or Delta version query performance comparison
  - Metadata-based scan stats sourced directly from Iceberg snapshot summary fields (`total-data-files`, `total-delete-files`, `total-records`, `total-position-deletes`, `total-equality-deletes`, `total-files-size`) via `_iceberg_snapshot_scan_stats()` — DuckDB's `EXPLAIN ANALYZE` is not reliably parseable over Arrow Flight SQL
  - MOR breakdown fields on `QueryPerformanceMetrics`: `data_files_scanned`, `delete_files_scanned`, `data_rows_scanned`, `delete_rows_scanned`
  - `rows_scanned` definition: `total-records + total-position-deletes + total-equality-deletes` (physical reads before merge apply)
  - Web UI shows MOR sub-rows only when at least one snapshot has delete files
  - Scan stats registered with `profiler.register_iceberg_scan_stats()` before query execution

- **Iceberg Metadata Patching** (`src/tablesleuth/services/iceberg_manifest_patch.py`)
  - `patched_iceberg_metadata(native_table, snapshot_id)` context manager — always writes a temporary local `metadata.json` before passing a table to DuckDB
  - Fixes DuckDB `current-snapshot-id` delete-file bleed: DuckDB's `iceberg_scan()` applies delete files based on the metadata's `current-snapshot-id` field, not the `version =>` argument; the patch overwrites it with the target snapshot ID
  - Fixes DuckDB rejection of uppercase `"PARQUET"` format strings in delete manifest entries; re-encodes affected manifests via fastavro with lowercased value
  - Handles local, S3, and `file://` URIs transparently; never yields the original path

- **API Test Suite** (`tests/api/`)
  - Smoke tests for all five routers using `fastapi.testclient.TestClient`
  - `test_main.py`, `test_parquet_router.py`, `test_iceberg_router.py`, `test_delta_router.py`, `test_config_router.py`, `test_gizmosql_router.py`
  - Requires `--extra web` / `uv sync --extra web`

- **New Makefile Targets**
  - `dev-web-install-npm` — installs Node.js dependencies in `web-ui/` (run once after checkout)
  - `dev-api` — starts FastAPI with hot-reload at `localhost:8000`
  - `dev-web` — starts Next.js dev server at `localhost:3000`
  - `build-web` — runs `npm run build` in `web-ui/`
  - `build-release` — runs `build-web` then copies `web-ui/out/` into `src/tablesleuth/web/`
  - `start-web` — runs `build-release` then launches `tablesleuth web`

### Changed

- **Dependency Upgrades** — all core libraries updated to latest versions
  - `pyiceberg` → 0.11.0+
  - `deltalake` → 1.4.2+
  - `textual` → 0.86.2+
  - `pyarrow` → 23.0.0+
  - `pandas` → 3.0.1+
  - `ruff` → 0.14.4+
  - `mypy` → 1.18.2+
  - `pytest` → 8.4.2+
- **Python version range** — now `>=3.13,<3.15` (added 3.14 upper bound)
- **Default catalog** — `tablesleuth.toml` default changed from `"local"` to `"glue"` to reflect typical production usage
- **Makefile** — replaced POSIX-only shell commands with Python equivalents for cross-platform (Windows) compatibility

### Fixed

- **Windows path handling** — `iceberg_manifest_patch.py` and `api/routers/iceberg.py` now correctly normalize Windows paths before passing to PyIceberg and DuckDB
- **Iceberg catalog serialization** — fixed `api/routers/iceberg.py` errors when serializing catalog objects with non-JSON-serializable fields
- **SPA fallback route** — removed FastAPI catch-all route that was intercepting `_next/static/*` asset requests and returning 404 for frontend JS/CSS bundles
- **Snapshot ID JavaScript precision** — Iceberg snapshot IDs (int64) are now serialized as strings in API responses to prevent silent precision loss in JavaScript (`Number.MAX_SAFE_INTEGER` is 2⁵³−1)
- **PyIceberg Windows path patch** — fixed path normalization for Windows-style absolute paths in the metadata patch context manager
- **npm ReDoS vulnerability** — resolved `minimatch` ReDoS security advisory in `web-ui/` dependencies; added `autoprefixer` for CSS compatibility

### Dependencies

- **New optional group `[web]`**: `fastapi>=0.131.0`, `uvicorn[standard]>=0.32.0`, `python-multipart>=0.0.12`, `fastavro>=1.9.0`

## [0.5.3] - 2026-01-25

### Changed

- **CLI Architecture Refactored** - Modular command structure with auto-loading
  - Split monolithic CLI file into focused command modules
  - Each command now in its own file: `init.py`, `config_check.py`, `parquet.py`, `iceberg.py`, `delta.py`
  - Implemented dynamic command discovery - new commands auto-register by convention
  - Shared utilities extracted to `helpers.py` module
  - Improved maintainability: 1000+ lines → ~200 lines per module (80% reduction)
  - Enhanced extensibility: adding new commands requires only dropping a file in `cli/` directory
  - All 110 CLI tests updated and passing
  - **Impact:** Significantly improved code organization and developer experience

- **Service Layer Improvements** - Enhanced abstraction and reduced coupling
  - **DeltaLogFileSystem abstraction** - Unified filesystem interface for Delta transaction logs
    - Eliminated ~250 lines of duplicated filesystem handling code
    - Single API for local and cloud storage operations
    - Reduced method complexity by 40% in forensics methods
  - **SnapshotPerformanceAnalyzer refactoring** - Explicit interface validation
    - Removed incomplete fallback logic that created misleading metrics
    - Added fail-fast validation at initialization with clear error messages
    - Eliminated code duplication: reduced from ~150 lines to ~90 lines (40% reduction)
    - Reduced cyclomatic complexity by 50% (8 → 4)
    - **Breaking change:** Profilers must implement `execute_query_with_metrics()` method

- **Code Metrics:**
  - Eliminated ~310 lines of duplicated code
  - Reduced complexity by 40-50% across refactored methods
  - All 165+ tests passing (110 CLI + 39 forensics + 16 analyzer)

### Documentation
- Updated architecture documentation to reflect modular CLI structure


## [0.5.2] - 2026-01-25

### Added

- **AWS CDK Infrastructure** - Production-ready CDK implementation for EC2 deployment
  - Complete infrastructure-as-code implementation replacing legacy boto3 scripts
  - Multi-environment support (dev, staging, prod) with CDK context-based configuration
  - Type-safe configuration using dataclasses and environment variables (no config.json anti-pattern)
  - Automated GizmoSQL service setup with systemd (auto-starts on boot)
  - Complete PyIceberg Glue integration pre-configured
  - Security best practices: least-privilege IAM, EBS encryption, VPC Flow Logs
  - Change preview with `cdk diff` before deployment
  - Comprehensive documentation in `resources/aws-cdk/`
- **Enhanced Iceberg Performance Analysis** - Comprehensive multi-factor performance comparison
  - Order-agnostic analysis that works regardless of snapshot chronology
  - Multi-factor attribution analyzing: data volume, file counts, MOR overhead, delete ratios, record counts, scan efficiency
  - Accurate MOR overhead detection (only shown when delete files actually exist)
  - Read amplification metrics comparing snapshots (e.g., 1.45x vs 1.00x)
  - Detailed contributing factors with specific metrics and percentages
  - Actionable compaction recommendations with specific thresholds (delete ratio > 10%, read amplification > 1.5x)
  - Comprehensive analysis output showing all performance factors, not just one

### Changed

- **AWS Deployment** - Migrated from boto3 scripts to AWS CDK
  - Removed legacy boto3 deployment scripts
  - Removed `config.json.template` in favor of CDK context and environment variables
  - Moved CDK infrastructure from `cdk/` to `resources/aws-cdk/`
  - Consolidated CDK documentation from 9 files to 5 files
- **PyIceberg Glue Integration** - Simplified dependency management
  - Added `glue` to main PyIceberg dependency: `pyiceberg[s3fs,sql-sqlite,glue]>=0.9.1`
  - Removed need for separate `tablesleuth[glue]` installation
  - Updated all documentation to reflect simplified installation
- **Performance Analysis** - Complete rewrite of `PerformanceComparison.analysis()` method
  - Changed from tracking delete file counts to passing full `IcebergSnapshotInfo` objects
  - Analyzes which snapshot is slower without assuming order
  - Considers multiple factors simultaneously instead of single-factor attribution
  - Provides structured output with bullet points and recommendations

### Fixed

- **MOR Overhead False Positive** - Fixed incorrect attribution of performance differences to MOR overhead
  - Performance analysis no longer assumes snapshot B is newer than snapshot A
  - MOR overhead only mentioned when slower snapshot has more delete files AND higher read amplification
  - Performance differences due to data volume now correctly identified with file count metrics
  - Analysis considers all contributing factors, not just delete files

### Documentation

- Updated README.md with v0.5.1 features and CDK deployment details
- Added `debug/MOR_OVERHEAD_FIX.md` documenting comprehensive performance analysis improvements
- Updated `resources/aws-cdk/README.md` with complete CDK deployment guide
- Consolidated CDK documentation (removed redundant Windows guide, merged spot instance limitation)
- Updated all GizmoSQL references to include full initialization commands
- Standardized GIZMOSQL_USERNAME and GIZMOSQL_PASSWORD references across documentation

## [0.5.0] - 2026-01-21

### Added

- **Glue Hive Table Support** - `parquet` command now supports AWS Glue Hive tables
  - Added `--region` flag to specify AWS region for Glue catalog queries
  - Automatic fallback from Iceberg to Glue Hive tables when catalog not found in `.pyiceberg.yaml`
  - Region resolution follows AWS conventions: `--region` flag > `AWS_REGION` env > `AWS_DEFAULT_REGION` env > default (`us-east-2`)
  - Helpful error messages when tables not found, with suggestions for troubleshooting
  - Detects Iceberg tables in Glue and provides configuration guidance
  - Caution: This is very slow to load if operated against a large table due to reading files for row counts.
- **Delta Lake Support** - Comprehensive forensic analysis for Delta Lake tables
  - New `delta` command for inspecting Delta Lake tables (local and S3)
  - Version history navigation and time travel support (`--version` flag)
  - File size analysis with small file detection and OPTIMIZE recommendations
  - Storage waste analysis tracking tombstoned files and reclaimable storage
  - DML operation forensics analyzing MERGE, UPDATE, DELETE with rewrite amplification
  - Z-Order effectiveness monitoring with data skipping metrics
  - Checkpoint health assessment with transaction log analysis
  - Intelligent optimization recommendations with priority levels (high/medium/low)
  - Partition distribution analysis with skew detection
  - Rewrite amplification trend tracking across operations
  - Support for cloud storage options (S3, Azure, GCS) via `--storage-option` flags
  - Schema change indicator in version history (asterisk marks versions with schema changes)
- **Delta Lake Services**
  - `DeltaAdapter` - Protocol-compliant adapter for Delta tables
  - `DeltaLogParser` - Transaction log parsing with commit info extraction
  - `DeltaForensics` - Static forensic analysis methods for optimization insights
- **Testing** - Comprehensive test suite with 78% overall coverage
  - 23 property-based tests using hypothesis (100 iterations each)
  - 29 unit tests for Delta forensics service
  - 33 unit tests for Delta adapter
  - 49 CLI tests covering all commands and options
  - Integration tests for adapter and protocol compliance
  - Parser tests for transaction log formats

### Changed

- **⚠️ BREAKING CHANGE: CLI Command Renamed** - `inspect` command renamed to `parquet`
  - The Parquet file analysis command has been renamed from `inspect` to `parquet` to establish a consistent format-oriented command structure
  - This change aligns the CLI with a clear pattern where top-level commands correspond to table format types
  - All functionality remains identical - only the command name has changed
- `parquet` command now tries Iceberg catalog first, then falls back to Glue database lookup
- Enhanced error messages for catalog-related failures with actionable suggestions
- Updated package description to explicitly mention Delta Lake support
- Added "delta-lake" to package keywords for better discoverability
- Enhanced documentation with Delta Lake features and examples
- **Refactored Delta Path Handling** - Eliminated code duplication
  - Extracted `get_filesystem_and_path()` into shared `delta_utils.py` module
  - Removed wrapper methods from both `DeltaAdapter` and `DeltaForensics`
  - Both classes now call the utility function directly
  - Reduces maintenance burden and ensures consistent behavior
  - Any future path handling fixes only need to be applied once
  - Code reduction: ~160 lines → ~100 lines (37% reduction)

### Documentation

- Added Delta Lake features section to README.md
- Added comprehensive Delta Lake guide to USER_GUIDE.md
- Updated CLI help text to include Delta Lake capabilities
- Created Delta Lake integration plan and implementation summary

### Performance

- **Delta Lake Version History Loading** - Fixed quadratic complexity (O(N²) → O(N))
  - Refactored `list_snapshots()` to use incremental state building
  - Each version file is now parsed exactly once instead of repeatedly
  - Performance improvement: 25x faster for 50 versions, 500x faster for 1000 versions
  - For a table with 1000 versions: ~180 seconds → ~0.36 seconds
  - Memory usage remains constant (O(F) where F = max active files)
  - Makes the tool usable for production Delta tables with substantial history

### Fixed

- S3 path discovery now properly handles S3 URIs (s3://bucket/path) for both single files and directories
- **s3a:// URI scheme support** - S3 paths using `s3a://` scheme (common in Spark/EMR) are now properly handled alongside `s3://` paths in all components (CLI, file discovery, and TUI display)
- **Non-Parquet S3 file error handling** - S3 files without `.parquet` or `.pq` extensions now raise a clear `ValueError` instead of silently returning an empty list
- **File list display consistency** - TUI file list now correctly strips both `s3://` and `s3a://` prefixes for consistent path display
- Glue Hive tables with S3 locations are now correctly discovered and inspected
- S3 file discovery now reads Parquet metadata to populate row counts (previously showed as None)
- File list view now displays partition directories in paths instead of just filenames, making it easier to distinguish files in partitioned tables
- Direct S3 path inspection now works correctly (e.g., `tablesleuth parquet s3://bucket/path/file.parquet`)
- Glue fallback error detection is now more specific - only triggers when catalog is missing from `.pyiceberg.yaml`, not when tables don't exist in a configured catalog
- Glue fallback now works correctly with mixed-case catalog names (e.g., "RateBeer")

### Migration Guide

**Update your command invocations:**

```bash
# Old (v0.4.x and earlier)
tablesleuth inspect data.parquet

# New (v0.5.0 and later)
tablesleuth parquet data.parquet
```

**Update your scripts and automation:**
- Replace all instances of `tablesleuth inspect` with `tablesleuth parquet`
- All command-line arguments and options remain unchanged
- Output format and behavior are identical

**Rationale:**
This change establishes a consistent, format-oriented command structure that improves clarity and supports future extensibility. The CLI now follows a clear pattern:
- `tablesleuth parquet <path>` - Analyze Parquet files
- `tablesleuth iceberg <metadata>` - Analyze Iceberg tables

This naming pattern makes it immediately clear which command analyzes which table format, improving the user experience and making the tool more intuitive for new users.

## [0.4.2.post1] - 2026-01-17

### Fixed
- **PyPI Package Display** - Fixed broken image links on PyPI project page
  - Changed relative image paths to absolute GitHub URLs
  - Images now display correctly on https://pypi.org/project/tablesleuth/
  - Uses `raw.githubusercontent.com` URLs for reliable image hosting

## [0.4.2] - 2026-01-17

### Added
- **Configuration Management Commands**
  - `tablesleuth init` - Interactive configuration file initialization
    - Creates `tablesleuth.toml` and `.pyiceberg.yaml` with comprehensive templates
    - Prompts for home directory (~/) or current directory (./) placement
    - Includes `--force` flag to overwrite existing files
    - Generates well-commented templates with multiple catalog examples
  - `tablesleuth config-check` - Configuration validation and testing
    - Validates all configuration files and syntax
    - Tests GizmoSQL connection
    - Checks PyIceberg catalog configuration
    - Shows configuration precedence and active values
    - Supports `-v/--verbose` flag for detailed output

### Changed
- **Configuration File Locations** - Simplified configuration paths
  - Removed `~/.config/tablesleuth/` directory approach
  - Now supports: `./tablesleuth.toml` (local) and `~/tablesleuth.toml` (home)
  - PyIceberg config: `./.pyiceberg.yaml` (local) and `~/.pyiceberg.yaml` (home)
  - Respects `PYICEBERG_HOME` environment variable for PyIceberg config location

- **Configuration Priority** - Clear precedence order
  1. Environment variables (`TABLESLEUTH_*`, `PYICEBERG_*`)
  2. Local config files (current directory)
  3. Home config files (home directory)
  4. Built-in defaults

- **Environment Variable Support**
  - `TABLESLEUTH_CONFIG` - Override config file path
  - Existing: `TABLESLEUTH_CATALOG_NAME`, `TABLESLEUTH_GIZMO_*`
  - PyIceberg native: `PYICEBERG_HOME`

- **Configuration File Renamed** - Consistency with package name
  - `table_sleuth.toml` → `tablesleuth.toml`
  - Updated all documentation and code references

### Fixed
- **Configuration Error Handling** - Improved error messages and handling
  - Fixed unhandled `FileNotFoundError` in `inspect` and `iceberg` commands when `TABLESLEUTH_CONFIG` points to non-existent file
  - Fixed unhandled exception in `config-check` command with invalid `TABLESLEUTH_CONFIG` environment variable
  - Both commands now show helpful error messages suggesting `tablesleuth init` instead of tracebacks
  - Added proper try-except blocks around `load_config()` calls in main CLI commands
  - Fixed misleading "No config file found (using defaults)" message after `TABLESLEUTH_CONFIG` error
  - Fixed incorrect init suggestion for non-config FileNotFoundError in `iceberg` command

- **Configuration Template TOML Syntax** - Fixed invalid TOML in generated config
  - Changed `default = null` to commented `# default = ""` (TOML doesn't support null type)
  - Generated config files now parse correctly without `TOMLDecodeError`
  - Affects `tablesleuth init` command output

- **Configuration Init Command** - Improved Windows compatibility
  - Removed backup file creation when using `--force` flag
  - Files are now directly overwritten instead of being backed up
  - Fixes Windows `FileExistsError` when running `init --force` multiple times
  - Simplifies the init process

- **S3 Tables Catalog Configuration** - Fixed incorrect catalog type and improved flexibility
  - Changed S3 Tables catalog from `type: glue` to `type: rest` with proper REST API settings
  - Added required REST API configuration: `uri`, `rest.sigv4-enabled`, `rest.signing-name`, `rest.signing-region`
  - Fixed hardcoded catalog name - now supports multiple S3 Tables catalogs
  - Users can specify which S3 Tables catalog to use with `--catalog` flag when using ARNs
  - Default catalog name "s3tables" is used when ARN is provided without `--catalog` flag
  - Added clear documentation and usage examples in template showing multiple S3 Tables catalogs
  - Clarified difference between Glue catalog and S3 Tables catalog

- **GizmoSQL Optional Component Handling** - Made GizmoSQL truly optional
  - `config-check` command no longer fails when GizmoSQL connection fails
  - Added `--with-gizmosql` flag to explicitly test GizmoSQL connection
  - GizmoSQL test is now skipped by default (shown as "⊘ Skipped")
  - Exit code 0 (success) when only optional components fail
  - Consistent with other optional checks like missing PyIceberg config

### Dependencies
- Added `pyyaml>=6.0.0` for PyIceberg config validation

## [0.4.1] - 2026-01-17

### Changed
- **Python Module Renamed to `tablesleuth`** - Complete consistency across package
  - Module directory renamed from `table_sleuth` to `tablesleuth`
  - All imports now use `from tablesleuth import ...`
  - Eliminates confusion between package name and import name
  - **Breaking Change:** Update all imports from `table_sleuth` to `tablesleuth`

### Migration
If upgrading from v0.4.0 (unreleased), update your imports:
```python
# Old
from table_sleuth import __version__
from table_sleuth.services import ParquetInspector

# New
from tablesleuth import __version__
from tablesleuth.services import ParquetInspector
```

## [0.4.0] - 2026-01-16 (Unreleased)

### Changed
- **Package Renamed to `tablesleuth`** - Unified package name for PyPI distribution
  - CLI command changed from `table-sleuth` to `tablesleuth`
  - Package name now matches tablesleuth.com domain
  - Improved discoverability on PyPI
- **Version Management** - Consolidated version to single source of truth in `__init__.py`
  - Removed hardcoded version from CLI
  - Version now imported from package
- **Enhanced PyPI Metadata**
  - Upgraded development status from Alpha to Beta
  - Added comprehensive classifiers for better discoverability
  - Added project URLs including homepage, documentation, and changelog
  - Added publishing tools (twine, build) to dev dependencies

### Added
- **GitHub Actions CI/CD** - Automated testing and publishing workflows
  - Multi-platform testing (Ubuntu, macOS, Windows)
  - Multi-version Python testing (3.13, 3.14)
  - Automated quality checks (ruff, mypy, bandit)
  - Automated PyPI publishing on release
  - Support for PyPI Trusted Publishing
- **PyPI Publishing Guide** - Comprehensive documentation for package publishing
  - Step-by-step publishing instructions
  - TestPyPI testing workflow
  - Automated release process documentation
  - Troubleshooting guide

## [0.3.0] - 2025-11-29

### Added
- **Strict MyPy Type Checking** - Comprehensive type annotations across the codebase
  - Enabled strict mypy configuration with `disallow_untyped_defs`, `disallow_incomplete_defs`, and `warn_return_any`
  - Added proper type annotations to all service classes and methods
  - Configured per-module overrides for third-party libraries without type stubs
  - Integrated mypy into pre-commit hooks with all required dependencies
  - Zero type errors in production code (only expected import-untyped warnings for PyArrow)

- **Enhanced Documentation**
  - Streamlined README.md with high-level feature overview and screenshot galleries
  - Organized documentation with clear navigation to detailed guides
  - Added visual comparison tables for Parquet and Iceberg interfaces
  - Improved quick start examples and configuration guidance

- **UI Improvements**
  - Removed subtitle from TUI header for cleaner interface
  - Updated application title to "Table Sleuth - Parquet Analysis"

### Changed
- **Code Quality Improvements**
  - Fixed import paths for IcebergAdapter (moved to `formats.iceberg`)
  - Removed unreachable backwards compatibility code in gizmo_duckdb.py
  - Added explicit type casts where needed for type safety
  - Improved error handling with proper type annotations

- **Pre-commit Configuration**
  - Added all required dependencies to mypy pre-commit hook
  - Configured proper module overrides for untyped libraries (pyarrow, fsspec, s3fs, etc.)
  - All pre-commit hooks now pass cleanly

### Fixed
- Type annotation issues in FileDiscoveryService, ParquetInspector, and GizmoDuckDbProfiler
- Missing return type annotations across multiple service classes
- Unused type ignore comments after fixing import paths
- Event handler type annotations in TUI views

## [Unreleased]

### Added

#### Performance Profiling for Merge-on-Read
- **Added performance profiling models** (`QueryPerformanceProfile`, `MergeOnReadPerformance`)
  - Measures query execution time with and without delete file application
  - Calculates merge-on-read overhead in milliseconds and percentage
  - Tracks rows scanned, rows returned, and rows deleted
  - Provides timing breakdown for data file scan, delete file scan, and merge operations
- **Extended ProfilingBackend protocol** with `profile_query_performance()` method
  - Allows backends to implement performance profiling
  - Optional method - backends can raise `NotImplementedError` if not supported
- **Comprehensive test suite** for performance profiling models
  - Tests overhead calculation, edge cases, and zero-division handling
- **Updated product specification** with performance profiling user story
  - Story 6: Performance profiling for merge-on-read queries
  - Helps engineers make data-driven decisions about table compaction
