# M9: Host on AWS

- **Status:** proposed 2026-12-31, not started. Fixes and interface changes to 1.0 come first
- **Goal:** the released images run on AWS, for one person, reachable from anywhere over HTTPS.
- **Done when:** you open the address in a browser, sign in, and inspect and profile a Glue table, an S3
  Tables table and a Delta table. No AWS key is stored anywhere. Whoever isn't signed in sees nothing.

Prices and AWS facts were looked up on 2026-12-31. Nothing in this plan has been run on AWS yet. The
section [Not verified](#not-verified) lists what the first steps have to prove.

## How it looks

```
browser ──HTTPS──► load balancer ──► web task: nginx + API ──► PostgreSQL (RDS)
                                              │                     ▲
                                              ▼                     │
                                       Valkey (ElastiCache) ◄── worker task ──► S3, Glue, S3 Tables
```

| On a PC | On AWS | Why |
|---|---|---|
| `frontend` and `api` | One Fargate task with both containers | They reach each other as `127.0.0.1`, so nothing has to find the API |
| `worker` | Its own Fargate task | A heavy query can't take the pages down with it |
| `migrate` | A container that runs first in both tasks | Compose's order, without a separate step that could be forgotten |
| `postgres` | RDS, PostgreSQL 16, `db.t4g.micro` | Backups and updates are done by AWS |
| `redis` | ElastiCache with Valkey, one node | Serverless would be a few dollars cheaper, but may only work as a cluster, which Celery doesn't support |
| `.env` | Secrets Manager, and plain settings in Terraform | |
| `.pyiceberg.yaml` | Environment variables, such as `PYICEBERG_CATALOG__GLUE__TYPE=glue` | **Tried:** the released image finds Glue and S3 Tables catalogs that way. No code to write |
| The AWS profile | A role of the task that can only read | No key exists that could leak |

- **Processor:** ARM, which costs 20% less. The images exist for both.
- **Region:** the one your tables are in. Reading from another one costs money for every GB.
- **Images** come from GHCR, where they are public. No registry on AWS.
- **Tables in local folders** can't be read there.

## The address and HTTPS

A certificate for the load balancer needs a name that you own. Three ways:

| Way | For | Against |
|---|---|---|
| **A. Own domain, a load balancer and a free certificate (ACM)** | The usual way, and Terraform describes all of it. AWS renews the certificate. The app works as it is. A subdomain of a domain you have already is enough | You need a domain |
| B. ECS Express Mode | Gives you `https://NAME.ecs.REGION.on.aws` with a certificate, without a domain. Uses the same kind of load balancer at the same price | New. Its Terraform resource only takes one container, so nginx and the API would have to be separate services. Whether it redirects HTTP isn't documented |
| C. CloudFront in front | Gives you `https://….cloudfront.net` without a domain, and hides the load balancer | One more part. CloudFront **removes** the header that tells TableSleuth about HTTPS, so the HTTPS check has to change |

**Recommended: A if you have a domain or would buy one, otherwise B.**

The load balancer answers HTTP only with a redirect to HTTPS and never passes it on. So a forged
`X-Forwarded-Proto` header changes nothing, whether or not AWS replaces it, which it doesn't document.

## Who can reach it

- **The load balancer is the only way in.** The tasks accept connections only from it, and the database
  and Valkey only from the tasks.
- **Which addresses may open it** is a setting without a default, so it is always a decision. **Recommended:
  your own address at first.** Then nobody else even sees the sign-in page. The price: when your provider
  gives you a new address, or you are travelling, you have to change it and apply again.
- **Limit on wrong passwords:** today it counts everyone together, so someone who keeps guessing can stop
  you from signing in. Behind the load balancer the visitor's real address is known, because AWS appends it
  as the last one. So it will count 10 per address, and 100 for everyone together. On a PC nothing changes.
- **Inside the private network, the load balancer talks to TableSleuth without encryption**, which is common.
  Encrypting it would need certificates in our containers. The connections to PostgreSQL and Valkey are
  encrypted.
- **Reading only:** the role uses the policy in `docs/aws-permissions.md`, limited to the buckets you name.
  This will be the first real test of that policy.

## What it costs

US East (Ohio), a month of 730 hours, in USD, before tax and data transfer:

| Part | Per month |
|---|---:|
| Load balancer, including its two public addresses | 24 |
| Web task: 0.5 vCPU, 1 GB | 14 |
| Worker: 1 vCPU, 4 GB | 34 |
| PostgreSQL with 20 GB | 14 |
| Valkey | 9 |
| Public addresses of the two tasks | 7 |
| Secrets, logs (estimated) | 4 |
| **Total, always on** | **about 106** |
| **Paused:** both tasks at 0 and the database stopped | **about 37** |

- **Pausing** is one variable for the tasks. The database is stopped separately, and AWS starts it again
  after 7 days.
- **Taking everything down** costs almost nothing: `terraform destroy` keeps a last snapshot of the
  database, and the next `apply` can start from it.
- **An alarm** sends you an email when the month passes an amount you choose.
- **No NAT gateway.** It would add $33. Instead the tasks have public addresses that accept nothing from
  outside.
- **Considered:** one task with everything in it, including Valkey, saves about $27. But a query that uses
  too much memory, or any update, would take down everything at once and lose the queue.

## Terraform

You know CDK, so the guide explains Terraform through it. It comes **before** any real resource:

- `docs/terraform.md`: installing it on Windows, signing in, the words for what you know from CDK, and a
  practice run that creates one bucket and deletes it again.
- Every pull request with Terraform shows its plan, says what each part is for, and names what it would be
  in CDK.

| In CDK | In Terraform | Watch out |
|---|---|---|
| `cdk bootstrap` | A bucket for the state, created once | |
| `cdk diff` | `terraform plan` | Read it every time. "Must be replaced" deletes first |
| `cdk deploy` | `terraform apply` | **No automatic way back.** What was made stays, and you fix and apply again |
| CloudFormation knows what exists | The **state** file does | Private, with versions and a lock |
| Constructs create roles and rules for you | You write them | More text, but nothing hidden |

- **Folders:** `infra/bootstrap/aws` and `infra/aws`. Azure gets its own, because the two have little in
  common.
- **No secrets in the state.** Terraform 1.11 and later can pass passwords on without saving them, and the
  AWS resources we need support it. You put `TABLESLEUTH_PASSWORD` into Secrets Manager yourself.
- **You run every `apply`**, from your PC. I only check the files, without access to your account. CI checks
  the format and that the files are valid, also without access.
- **The database is protected** against deletion, in Terraform and in AWS.

## Work

One pull request each, in this order. You merge each one.

1. [ ] **The app behind a load balancer** (no AWS needed)
   - Health check: the load balancer asks with an IP address as the name, which `ALLOWED_HOSTS` refuses.
     nginx passes `/api/health`, and only that, on under a name that is always allowed
   - Wrong passwords per visitor, as above
   - Two tasks may start migrations at the same moment, so they take turns with a lock in PostgreSQL
   - Encrypted connections to PostgreSQL and Valkey. **Found while planning:** with a `rediss://` address and
     nothing else, Celery connects without checking the certificate, while the API does check it. The
     setting has to demand it, and TableSleuth refuses to start otherwise
   - Credentials of a role change while a task runs. They are read once at the start of a step today, so a
     task of up to an hour could outlive them
   - CI runs all of this together with a stand-in for the load balancer, using encrypted connections
2. [ ] **Terraform guide and groundwork:** `docs/terraform.md`, the state bucket, the practice run, checks in CI
3. [ ] **Network and data:** network, rules, PostgreSQL, Valkey, secrets, cost alarm
4. [ ] **The app:** roles, both tasks, load balancer, certificate, address, logs kept for 30 days
5. [ ] **Try it and write it down:** the checks below, `docs/aws.md` with setting up, updating, going back,
   changing the password, pausing, restoring and taking down. Then release 1.1

## How it is checked

| What | How |
|---|---|
| Works | The quickstart's script against the real address, plus Glue, S3 Tables and Delta |
| Closed | From another network: every address without signing in, HTTP, the tasks and the database directly |
| Can't write | IAM's policy simulator for the role. No attempt to write to a real table |
| Survives | Stop each task during an inspection. Update during an inspection |
| Backup | Restore a database snapshot into a second database and compare |
| Going back | From the new version to the one before. Migrations don't go back, so this is described |
| Cost | Compare the real bill after a week with the table above |

## Not included

Several users, more than one copy of a part, scaling by load, deploying from GitHub, access to private
networks, moving the history from your PC, and Lake Formation.

## Not verified

- That Fargate gives the containers a writable `/tmp` when everything else is read-only, as on a PC
- Whether health checks of the worker work there as they do in Compose
- That 4 GB is enough for the worker. On a PC two inspections of the largest test table used up to 2 GB
- Prices of a domain and of its DNS zone (about $15 a year and $0.50 a month, from memory)
- Whether AWS replaces an `X-Forwarded-Proto` header sent by the browser. The design doesn't depend on it

## Decisions for you

1. **Do you own a domain,** or would you buy one? It decides between A and B.
2. **Is about $106 a month always on, or $37 paused, acceptable?** If not, a single task is the first saving.
3. **Only your own address at first,** or open to everyone who has the password? Recommended: only yours.
