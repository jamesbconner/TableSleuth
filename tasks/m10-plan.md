# M10: Azure

- **Status:** proposed 2026-12-31, not started. Comes after M9
- **Goal:** TableSleuth reads tables in Azure storage, from a PC as well as when hosted, and the released
  images also run on Azure.
- **Done when:** the images that run on AWS run on Azure, and someone who signed in there inspects and
  profiles a Delta and an Iceberg table in Azure storage. No Azure key is stored in the hosted version.

These are two separate things: **part A** reads tables in Azure and is useful on your PC alone. **Part B**
hosts TableSleuth there. Each can be released by itself.

Prices and facts were looked up on 2026-12-31. Nothing here has been run on Azure yet. See
[Not verified](#not-verified).

## Part A: tables in Azure storage

### Signing in

The rule of `storage/aws.py` stays: **one place finds the credentials, and every library gets the result.**
Microsoft's own library (`azure-identity`) finds them and returns a token that is valid for about an hour.

| Library | How it takes the token | Known from |
|---|---|---|
| DuckDB 2.0 | `PROVIDER access_token` in its `azure` extension, for one location at a time | Its documentation |
| delta-rs | The option `bearer_token` | Its documentation |
| PyArrow, which also reads for PyIceberg | **Takes no token.** It looks for the sign-in itself, with the same rules | Its documentation |

So PyArrow is the exception, and could sign in as someone else than the others. Step 1 has to prove that
they agree.

| Where TableSleuth runs | Sign-in |
|---|---|
| On your PC | An app registration in Entra ID that may only read. Its id and secret are in `.env`. Azure's command line can't be used, because the containers don't have it |
| On Azure | A managed identity. Nothing to store |

Both get the role **Storage Blob Data Reader**, for the containers you choose. It can't change any data. It
can create signed links for reading, which TableSleuth never does.

### Safety

- Accepted addresses: `abfss://CONTAINER@ACCOUNT.dfs.core.windows.net/…`, and its older forms. **Only
  Microsoft's own storage addresses.** A token works wherever it is sent, unlike an AWS signature. So a
  table's metadata must not be able to send it to another server.
- Everything else stays: read-only, no guessing, clear messages, and nothing downloaded at run time. The
  image therefore gets DuckDB's `azure` extension, which exists for Intel and ARM.

### Which tables

| Kind | In M10 |
|---|---|
| Delta by path | Yes |
| Iceberg by path | Yes |
| Parquet files and folders | Yes |
| Findings, comparisons, samples, profiles, speed tests, console | Yes, as on S3 |
| Unused files | Yes. A listing of the storage account must be complete, or there is no result |
| Iceberg REST catalogs that hand out Azure access | Not yet. **You have none to test with,** and untested support would be a guess |
| Microsoft Fabric (OneLake), Unity Catalog | Not yet, for the same reason |

### Test tables

You have no tables in Azure. Two things replace them:

- **Azurite,** Microsoft's emulator, in CI. It doesn't support Data Lake storage, so it only proves part of it.
- **A small storage account of yours,** with copies of our test tables and Spark's answers. A few MB, so
  cents a month. Iceberg writes full addresses into its files, so those tables are written again for Azure.

## Part B: hosting on Azure

| On AWS (M9) | On Azure | Difference |
|---|---|---|
| Load balancer, certificate and domain | Part of Container Apps | HTTPS address included, and HTTP is redirected. An own domain is optional, with a free certificate |
| Web task | A container app with nginx and the API | The same, on Intel. ARM images aren't supported |
| Worker, always on | A container app that **starts when there is work** | See below |
| RDS | Azure Database for PostgreSQL, `B1ms` | |
| ElastiCache | Azure Managed Redis, `B0`, not as a cluster | The older Azure Cache for Redis is being retired |
| Secrets Manager | Key Vault | |
| Role | Managed identity | |
| S3 bucket for the Terraform state | A storage container | |

**The worker starts when there is work.** Always on, it would cost about $158 a month, and only when it runs
about $0.22 an hour. The usual rule counts the waiting tasks in Redis. **That would be wrong here:** the
queue is empty while the only task runs, so Azure would stop the worker in the middle of it after about 5
minutes, and start again from the beginning, forever. Instead the rule asks PostgreSQL how many tasks are
waiting or running, because that is where the truth about tasks is.

The price: the first task after a break waits for the worker to start, up to about a minute. The Status page
has to say "starts when needed" instead of "No worker answered".

**AWS tables from Azure** would need stored AWS keys, so they aren't included. Each cloud reads its own
tables.

### What it costs

East US 2, a month of 730 hours, in USD, before tax and data transfer:

| Part | Per month |
|---|---:|
| Web app: 0.5 vCPU, 1 GB | 12 when mostly idle, up to 39 |
| Worker: 2 vCPU, 4 GB, for 30 hours of work | 7 |
| PostgreSQL with 32 GB | 16 |
| Redis, without a second copy | 12 |
| Private connection to Redis | 7 |
| Logs (estimated) | 2 |
| **Total** | **about 55 to 85** |

A free monthly allowance of Container Apps isn't subtracted. It is worth about $5. It is cheaper than AWS
because the load balancer is included and the worker only runs when needed.

## Work

One pull request each, in this order. You merge each one.

**Part A**

1. [ ] **Try it first,** as in M0: one sign-in for all three libraries, against a real storage account, for
   Delta, Iceberg and Parquet, also after the token has expired. What was found goes into
   `docs/decisions/`. **If something doesn't work, this plan changes here**
2. [ ] **Addresses and sign-in:** Azure addresses in `storage/paths.py`, `storage/azure.py`, and Azure on the
   Status page
3. [ ] **Reading:** Delta, Iceberg and Parquet, with DuckDB's extension in the image
4. [ ] **Everything else and the guide:** unused files, console, error messages, `docs/azure-permissions.md`,
   and checks against Spark's answers. Then a release

**Part B**

5. [ ] **Terraform for Azure:** state, network, PostgreSQL, Redis, Key Vault, identity, cost alarm. The guide
   from M9 gets a section on what differs
6. [ ] **The app:** both container apps, the rule that starts the worker, and the Status page's wording
7. [ ] **Try it and write it down:** the same checks as in M9, and `docs/azure.md`. Then a release

## How it is checked

- The checks of M9, by the same script, against the Azure address.
- Counts and rows of every test table in Azure equal Spark's answers, and equal the same table on a PC.
- A made-up table whose metadata names another server: no token is sent there.
- A task longer than 5 minutes isn't stopped by the rule that starts the worker, and the worker does stop
  afterwards.
- With the rights to one container removed, the message says so.

## Not included

Writing anything, Google storage, Azure Government and China, sign-in with Microsoft accounts, and the
catalogs listed above.

## Not verified

- That one sign-in works for all three libraries (step 1)
- How long a token lasts for an identity on Container Apps, and that it can be replaced during a long task
- That Container Apps allows the PostgreSQL rule with a database in a private network
- That the default `….azurecontainerapps.io` address has a certificate. The documentation says that HTTPS is
  always used, but not in one sentence that it includes this address
- Whether the web app counts as idle while a page is open. This is the difference between $12 and $39

## Decisions for you

1. **Part A before part B?** Recommended: yes. Hosting on Azure has little use before it can read tables there.
2. **May the worker sleep** when there is nothing to do? Recommended: yes. It saves about $150 a month and
   costs up to a minute at the first task.
3. **Do you have an Azure subscription** where you can create a small storage account and an app registration
   that may only read it? Step 1 needs both.
