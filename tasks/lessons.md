# Lessons

## Background is not a requirement (2026-12-29)

- **What happened:** The user described how 0.6 was deployed (TUI and GizmoSQL on one EC2 instance) to explain a question about remote access. I recommended EC2 as the main target for 1.0.
- **Rule:** When the user describes the old version, treat it as context. Keep the direction already chosen for the new version (containers) and answer the question within it.
- **Check:** Before recommending a deployment, ask whether the user said they want it, or only that it used to work that way.

## Fetch before comparing branches (2026-12-29)

- **What happened:** I said six `v0.6.1` commits were missing from `main` and proposed a pull request. I had compared against a stale local `main`; GitHub already had them.
- **Rule:** Run `git fetch` and compare with `origin/main`, and check `gh pr list --state all`, before saying a branch is unmerged.

## Read check results before merging (2026-12-30)

- **What happened:** I promised to merge #73 only once macOS passed, but chained the merge to the exit code of `gh pr checks`. The macOS jobs had been cancelled without running, and the merge went ahead.
- **Rule:** Before merging, read every check's result and require `pass`. Cancelled, skipped or never-started checks are not passes; report them and ask.

## Find out why before proposing to remove (2026-12-30)

- **What happened:** The user asked what 0.6's SQLite catalog was for. I answered from one service file and proposed dropping it, without reading the 0.6 documentation or history.
- **Rule:** Before removing or replacing something from 0.6, read its documentation, the code that uses it and the commits that added it. State the need it served, then show how 1.0 meets that need.
- **Check:** Can I say what the user could do because of it?

## The user chooses when to merge (2026-12-30)

- **What happened:** I ended most reports by asking to merge, often in the same question as the next step or a plan's approval. The user answered: "I choose when to merge to main."
- **Rule:** Report that a pull request is ready, with its check results, and leave it there. Approving a plan or asking for the next piece is not approval to merge.
- **Check:** Did the user say to merge this pull request? If not, build the next piece on top of its branch.

## Damage a test table before trusting a library (2026-12-30)

- **What happened:** delta-rs matched Spark on every Delta test table, so its counts were taken as right. With the start of the log removed, it gave too few files and no error. A test table where only some files have deletion vectors made its flat list fail, which M2's check had used all along.
- **Rule:** Before using a library's numbers, try it on tables that are damaged, cleaned up or only partly use a feature. Every new test table should mix files with and without the feature.

## Read what an alert points to before fixing it (2026-12-30)

- **What happened:** CodeQL flagged an `assert` in a new test. I changed two others that looked likely and pushed, which cost another round of checks. The flagged line was a `pop()` further down.
- **Rule:** Open the exact line and commit that a check names before changing anything. Keep calls that change something out of `assert`.

## Run a test folder on its own after moving shared test files (2026-12-30)

- **What happened:** I deleted the unused `tests/conftest.py`. Everything passed here, but GitHub runs `tests/db` alone, and without that file it could no longer import its neighbors.
- **Rule:** After removing or moving a `conftest.py` or `__init__.py`, run the same commands as the workflow file, folder by folder.

## Ask how a deployment will be used before designing it (2026-12-31)

- **What happened:** The plans for AWS and Azure replaced PostgreSQL and Redis with managed services and assumed a service that runs all year. The user wants the same containers, put there for a few days and then removed.
- **Rule:** Hosting changes where the application runs, not what it is made of. Keep the containers of `docker-compose.yml`, and offer services of a cloud only as a later feature. Before designing a deployment, state how long it lives, who starts and removes it, and what may be lost.
- **Check:** Does the plan replace a part of the application that nobody asked to replace?

## "Set the version" means the number in the application (2027-01-01)

- **What happened:** The user asked to set the version to 1.0.1. I only wrote that number in the plan, the issues and the pull requests, with the commit message "Call this round 1.0.1 after all". The application stayed at 1.0.0, and the user found out one pull request later.
- **Rule:** When the user names a version, change it in the files that `CONTRIBUTING.md` lists, in the pull request they are talking about. If something speaks against that, ask before doing anything else. Mentioning it in the report is not enough.
- **Check:** Does `src/tablesleuth/__init__.py` have the version that the user named?

## Nobody uses 1.0 yet, so don't build for earlier versions (2027-01-01)

- **What happened:** The page with the limits moved to Settings, and I made its old address lead there, with a test. The user said that nobody uses this version yet, so it was work for nobody.
- **Rule:** Until the user says that others use TableSleuth, change addresses, the API and stored results freely. Leave out redirects, old names and anything that only reads what an earlier version wrote.
- **Check:** Is there code here that only matters to somebody who used an earlier version?
