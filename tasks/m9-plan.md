# M9: Run on AWS for a few days

- **Status:** approved 2026-12-31, not started. Fixes and interface changes to 1.0 come first
- **Goal:** put TableSleuth on AWS with one command, use it for a few days, and remove it with another.
- **Done when:** after `terraform apply` you open an HTTPS address, sign in, and inspect and profile a Glue
  table, an S3 Tables table and a Delta table. After `terraform destroy` nothing is left that costs money.

**The application stays as it is.** The same containers run as on a PC, with PostgreSQL and Redis among them.
Managed databases and other services of AWS are not part of this. They may be a feature of a later version.

Facts and prices were looked up on 2026-12-31. Nothing has been run on AWS yet.

## How it looks

```
              ┌─ one Fargate task ────────────────────────────┐
browser       │ frontend ─► api ─► postgres                   │
   │          │              └──► redis ◄── worker            │──► S3, Glue, S3 Tables
   └─ HTTPS ─►│                                               │    (may only read)
load balancer └───────────────────────────────────────────────┘
```

- **One task holds all containers,** as Compose does. In a task they reach each other as `127.0.0.1`, so
  only the addresses in the settings change.
- **Tried on a PC with the released 1.0.0 images:** all five containers sharing one network, started without
  any order. A table was inspected, and after the worker was killed and started again everything was still there.
- **Size:** 2 vCPU and 8 GB on ARM. Each container has its own memory limit, so a heavy query can only stop the
  worker. AWS then restarts that container and leaves the others alone.
- **Access to tables:** a role that may only read the buckets you name, from `docs/aws-permissions.md`. No key is
  stored.
- **Catalogs:** environment variables instead of `.pyiceberg.yaml`. Also tried with 1.0.0, for Glue and S3 Tables.

## The address and HTTPS

**ECS Express Mode.** It sets up the load balancer and gives an address like
`https://NAME.ecs.REGION.on.aws`, including the certificate. **You need no domain.** It accepts a task with
several containers, which is what we have.

It is new, and Terraform reaches this part of it only through AWS's second provider (`awscc`). If it doesn't
work out in step 3, the fallback is an ordinary load balancer with a free certificate, for which you would need
a domain.

## What is lost, and when

The database lives inside the task. **It is gone when you remove the deployment, when you change its version,
and when AWS replaces the task,** for example after a hardware fault. It survives the restart of a container.

| Lost | Comes back |
|---|---|
| The list of tables | Add them again |
| Snapshots, schemas, files, findings | Inspect again. They are read from the tables |
| Dismissed findings, your limits, speed tests, profiles, recorded trends | No |

That is accepted, because it keeps everything simple. To keep something, download it before you remove the
deployment:

- **A download on the Status page,** for anyone who is signed in. It is one file with a copy of the database and
  the settings in use. The same page runs on a PC, AWS and Azure, so it works in all three.
- **No secrets in it.** Passwords, keys and logins of catalogs are left out, and the file says which ones.
- **On a PC,** `make.py restore` reads the database from it, so you can look at the results after the deployment is
  gone. Loading it into a new deployment in the cloud isn't included.
- **It can't help when AWS replaces the task** without warning. Only what you downloaded before is kept.

## What it costs

US East (Ohio), in USD, before tax and data transfer:

| Part | Per day |
|---|---:|
| The task: 2 vCPU, 8 GB | 2.24 |
| Load balancer | 0.54 |
| Public addresses: two for the load balancer, one for the task | 0.36 |
| **Total** | **about 3.15** |

About **$10 for three days, $22 for a week.** After removing it: nothing.

A deployment that is forgotten costs about $95 a month. So it comes with a budget that sends you an email when
the month passes an amount you choose.

There is no "pause": the load balancer would keep costing money, and the data would be gone anyway.

## Terraform

`docs/terraform.md` explains it for someone who knows CDK, with what each step is called there.

| In CDK | In Terraform | Watch out |
|---|---|---|
| `cdk diff` | `terraform plan` | Read it. "Must be replaced" deletes first |
| `cdk deploy` | `terraform apply` | No automatic way back: what was made stays, and you fix and apply again |
| `cdk destroy` | `terraform destroy` | Removes everything that it made |
| CloudFormation knows what exists | A **state file** does | Without it, `destroy` finds nothing |

- **The state stays on your PC,** ignored by Git, like `.env`. A shared one in a bucket would be one more thing to
  set up and to leave behind, and you are the only user. Everything carries the label `tablesleuth`, so that it
  can be found and removed by hand if the file is ever lost.
- **Your password** comes from a file next to it, also ignored by Git. It goes to AWS's Parameter Store, which is
  free, and doesn't end up in the state.
- **You run every `apply` and `destroy`.** CI checks the format and that the files are valid, without an account.

## Changes to the application

| Change | Why |
|---|---|
| nginx answers the health check under any name | The load balancer may ask with an IP address as the name, and gets "400" today (tried) |
| Credentials that change while a task runs | A role's credentials are replaced every few hours. A step of an inspection keeps those it started with. Try it first, and only change it if needed |
| The download of the database and settings | The data ends with the deployment. The image needs `pg_dump` of the same version as the database, because an older `pg_restore` can't always read a newer copy |

Nothing else. The limit on wrong passwords stays: someone who keeps guessing can hold up new sign-ins, but
the address is new each time and exists for days.

## Work

1. [ ] **Groundwork:** the health check, a test in CI that runs all containers as one unit, and
   `docs/terraform.md` with a practice run that makes one bucket and removes it
2. [x] **The download** on the Status page, and `make.py restore` reading it. Done in 1.0.4
3. [ ] **`infra/aws`:** network, role, task, address, budget. You run it, and we fix what doesn't work
4. [ ] **Check and write down:** `docs/aws.md` with starting, using, changing the password, downloading and removing. Then
   release 1.1

## How it is checked

| What | How |
|---|---|
| The download | Restored on a PC, it shows the same tables, findings and trends. Searched for every password and key that was set |
| Works | The quickstart's script against the real address, then Glue, S3 Tables and Delta |
| Closed | Every address without signing in, HTTP, and each container's port from outside |
| Can't write | IAM's policy simulator for the role. No attempt to write to a real table |
| A container dies | A query that uses too much memory stops only the worker |
| Leaves nothing behind | After `destroy`, search the account for the label. Do it twice, from `apply` to `destroy` |
| Cost | The bill of one day against the table above |

## Not included

Managed databases, several users or copies, scaling, updating a running deployment, deploying from GitHub, and
tables in local folders.

## Not verified

- **How long the start takes.** In the two tries on a PC it was ready after 5 seconds once, and after 61 the other
  time. The cause isn't known yet. The test in step 1 has to find it
- Express Mode together with five containers, `awscc`, and a complete removal of its load balancer. AWS writes
  that unused ones are removed, but not when
- Whether it redirects HTTP to HTTPS. If not, HTTP must be closed, because TableSleuth refuses it anyway
- Whether the address can be limited to your own IP address
- That a container can have a writable `/tmp` when everything else is read-only

## Decided on 2026-12-31

1. The data may be lost when a deployment ends, but the database and settings can be downloaded before.
2. Relying on Express Mode is fine.
