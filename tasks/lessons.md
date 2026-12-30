# Lessons

## Background is not a requirement (2026-12-29)

- **What happened:** The user described how 0.6 was deployed (TUI and GizmoSQL on one EC2 instance) to explain a question about remote access. I recommended EC2 as the main target for 1.0.
- **Rule:** When the user describes the old version, treat it as context. Keep the direction already chosen for the new version (containers) and answer the question within it.
- **Check:** Before recommending a deployment, ask whether the user said they want it, or only that it used to work that way.

## Fetch before comparing branches (2026-12-29)

- **What happened:** I said six `v0.6.1` commits were missing from `main` and proposed a pull request. I had compared against a stale local `main`; GitHub already had them.
- **Rule:** Run `git fetch` and compare with `origin/main`, and check `gh pr list --state all`, before saying a branch is unmerged.
