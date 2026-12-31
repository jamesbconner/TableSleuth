# 0003: One password, and HTTPS outside of the own computer

- **Date:** 2026-12-31
- **Status:** accepted

## Situation

TableSleuth had no login. The API key didn't change that, because nginx added it to every request. Whoever
could open the application could read tables with the operator's AWS profile. It is usually used by one
person, on their own computer, and later on AWS and Azure.

## Decision

- **One password, in the settings,** and a sign-in page. It comes from `.env`, or from where
  AWS and Azure keep such settings. Nothing starts without it.
- **HTTP only on the own computer.** Everywhere else, HTTPS has to come from the load balancer.
- **A signed cookie,** with nothing stored. Sessions in Redis or PostgreSQL would lock people out when that
  is down, also from the page that says so.
- **The API key is only for programs.**

## Not chosen

| | Why not |
|---|---|
| The browser's own password box, checked by nginx | No proper way to sign out, and live updates may not work in every browser |
| Choosing the password on the first visit | On a public address, a stranger could be first |
| Accounts, or signing in with Google or a company account | Too much for one person. Nothing here prevents adding it |
| A library for sessions | Python has what is needed: `scrypt`, `hmac` and `secrets` |

## What this costs

- A copied cookie works until it ends after 30 days, or until the password changes.
- The limit of 10 wrong passwords a minute counts for everyone together, because addresses can't be told
  apart reliably behind a load balancer. So someone who keeps guessing can stop others from signing in
  meanwhile. Each copy of the API counts for itself.
- `X-Forwarded-Proto` is believed. Someone who forges it only gives up the protection of their own
  connection. **Hosting must make sure that the load balancer is the only way in,** and that it replaces
  that header.
- The load balancer sees the password. Whether the way from there to TableSleuth is encrypted too, is
  decided with the hosting.
