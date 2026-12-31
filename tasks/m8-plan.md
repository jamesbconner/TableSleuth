# M8: Harden and release 1.0

- **Status:** approved 2026-12-31
- **Goal:** TableSleuth can be left running, and someone else can install it.
- **Done when:** a clean machine reaches its first inspected table using only the quickstart, and 1.0.0 is
  released.

No new analysis in this milestone.

## What was tested

Made-up tables with 100,000 files in 1,000 commits, on this PC's own disk, with the real inspection code:

| | Iceberg | Delta |
|---|---|---|
| First inspection | 5 seconds | 41 seconds |
| Second, with nothing new | 0.3 seconds | 0.8 seconds |
| Most memory used | 0.4 GB | 1.0 GB |
| Slowest page | 0.09 seconds | 0.07 seconds |

So the design holds at this size. Not covered by this: S3, where Iceberg needs a request for each of the
1,000 manifests; tables with many delete files; and several inspections at once.

| Other question | Result |
|---|---|
| How much does the app keep? | About 45 bytes for each file in a list, so 4.5 MB for each version of a table with 100,000 files. Each table keeps its 10 newest lists. Records of tasks are never removed. (An earlier version of this plan overlooked the 10 lists) |
| Known vulnerabilities in the libraries? | None in Python (`pip-audit`) or in the frontend's (`npm audit`). The system packages in the images were not scanned |
| Can another website start tasks here? | No, such a request is refused |
| Do the containers run without root? | The worker does. nginx starts as root, and answers requests as its own user |
| Is there a backup? | No, and no description of one |
| Is the README current? | No. It still says that TableSleuth can't inspect tables |

### Added by the first pull request

In the real application, with S3's delays imitated:

- Both tables inspected at once took 13 and 58 seconds and 1.7 GB. No page took more than 0.25 seconds.
- Unused files of an Iceberg table whose manifests were never merged take 4 minutes. Each of its 1,000
  versions names nearly all manifests again.
- 0.15 seconds more for each manifest, as on S3, makes the first Iceberg inspection 30 seconds.
- Credentials that expire halfway give a partial result that says so.
- Fixed: without Redis every progress message waited 4 seconds, a task whose queue was lost waited
  forever, and a full database disk had no message of its own.

## Pull requests

1. [x] **Load and failures**
   - The large test tables become a `make.py` command, too slow for every pull request.
   - The same with slow storage, many delete files, and several inspections at once.
   - Lower the memory for Delta if the cause is ours.
   - Stop the worker, Redis and PostgreSQL in the middle of a task, fill the disk, and let credentials
     expire. Each must end in a clear message, and nothing may be stuck afterwards.
2. [x] **Cleanup and backup**
   - Old tasks are removed by themselves, after a time that you can change (decision 1).
   - `make.py backup` and `make.py restore`, tried with a real restore into an empty database, also from an
     older version of the app.
3. [x] **Security review**
   - Credentials, paths, errors, logs and the SQL console, each attacked on purpose.
   - Images scanned in CI, a content security policy for the pages, and passwords that aren't the default
     one when the app is opened to a network.
   - The read-only AWS policy stays a recommendation that was not tried for real (decision 3).
4. [x] **Accessibility, interface review and export**
   - Findings as a CSV file (decision 4), with the same protection against formulas as the console's.
   - Every page by keyboard only, in both themes, and with an automatic check that stays in the tests.
   - Wording, empty pages and error messages read as a newcomer would.
5. [x] **Documentation**
   - Quickstart, setup, features, troubleshooting, API, architecture and a guide for developers. The
     quickstart uses the test tables, so it needs no table of your own.
   - Screenshots only show test tables, never yours.
   - `CONTRIBUTING.md` still describes 0.6 in places. What is left of 0.6, such as `tablesleuth.toml`,
     goes (decision 5).
   Added on 2026-12-31: [x] **Sign-in** with one password, before the release. Plan and progress:
   `tasks/sign-in-plan.md`
6. [ ] **Release**
   - Images for Intel and ARM, built by GitHub for each version tag (decision 2), and Compose using them, so
     that installing needs no build.
   - Version 1.0.0, changelog and release notes, with what 0.6 had and 1.0 doesn't.
   - The quickstart followed on a clean machine at GitHub.

The release itself is a tag, which I only create when you say so.

## Decisions

1. **What is removed by itself?** Tasks after 90 days, except the newest result of each kind for every
   table. History, trends and findings stay forever. File lists were to go after 90 days too, but that rested
   on a wrong number: a table keeps only its 10 newest lists already, so they don't pile up. Left as it is.
2. **Where do the images go?** GitHub's own registry, public like the repository.
3. **A read-only AWS profile?** The user can create the policy, but doesn't develop with it. So it stays a
   recommendation, and nothing may depend on it. `docs/aws-permissions.md` says whether it was tried.
4. **Export?** Findings as CSV, to start with. Other formats and comparisons can come later.
5. **`tablesleuth.toml`?** Deleted. Only 0.6 read it.

## Not in 1.0

Hosting (M9 and M10), Azure and Google storage, scheduled inspections, logins, `PIVOT` in the console,
and Python 3.15, which waits for PyIceberg.

## Risks

- **The first real user is the test.** Everything ran on one PC so far. The clean machine at GitHub finds missing
  steps, but not unclear ones.
- **Two hidden limits on S3.** Many requests can be slowed down by AWS, and temporary credentials can expire
  during a long inspection. The slow storage in the first pull request imitates only the first.
