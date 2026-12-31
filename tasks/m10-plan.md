# M10: Azure

- **Status:** proposed 2026-12-31, second version, not started. Comes after M9
- **Goal:** TableSleuth reads tables in Azure storage, from a PC as well as on Azure, and can be put on Azure for
  a few days in the same way as on AWS.
- **Done when:** after `terraform apply` you sign in at an HTTPS address, and inspect and profile a Delta and an
  Iceberg table in Azure storage. After `terraform destroy` nothing is left that costs money.

These are two separate things. **Part A** reads tables in Azure and is useful on your PC alone. **Part B** puts
TableSleuth there. Each can be released by itself.

**The application stays as it is,** as in M9: the same containers, with PostgreSQL and Redis among them.

Facts and prices were looked up on 2026-12-31. Nothing has been run on Azure yet.

## Part A: tables in Azure storage

This is a new feature, so it is where the work is.

### Signing in

The rule of `storage/aws.py` stays: **one place finds the credentials, and every library gets the result.**
Microsoft's own library (`azure-identity`) finds them and returns a token that is valid for about an hour.

| Library | How it takes the token |
|---|---|
| DuckDB | `PROVIDER access_token` in its `azure` extension |
| delta-rs | The option `bearer_token` |
| PyArrow, which also reads for PyIceberg | **Takes no token.** It looks for the sign-in itself, by the same rules |

So PyArrow is the exception, and could sign in as someone else than the others. Step 1 has to prove that they
agree.

| Where TableSleuth runs | Sign-in |
|---|---|
| On your PC | An app registration in Entra ID that may only read. Its id and secret are in `.env`. Azure's command line can't be used, because the containers don't have it |
| On Azure | A managed identity. Nothing to store |

Both get the role **Storage Blob Data Reader** for the containers you choose, which can't change any data.

### Safety

- **Only Microsoft's own storage addresses** are accepted, such as
  `abfss://CONTAINER@ACCOUNT.dfs.core.windows.net/…`. A token works wherever it is sent, unlike an AWS signature.
  So a table's metadata must not be able to send it to another server.
- Everything else stays: read-only, no guessing, clear messages, and nothing downloaded at run time. The image
  therefore gets DuckDB's `azure` extension, which exists for Intel and ARM.

### Which tables

| Kind | In M10 |
|---|---|
| Delta and Iceberg by path, Parquet files and folders | Yes, with everything that works on S3, including unused files |
| Iceberg catalogs: REST with Azure access, Fabric (OneLake), Unity Catalog | Not yet. **You have none to test with,** and untested support would be a guess |

### Test tables

You have no tables in Azure, so two things replace them:

- **A small storage account of yours** with copies of our test tables and Spark's answers. A few MB, so cents a
  month. Iceberg writes full addresses into its files, so those tables are written again for Azure.
- **Azurite,** Microsoft's emulator, in CI. It doesn't support Data Lake storage, so it only proves part of it.

## Part B: on Azure for a few days

As in M9, with these differences:

| On AWS | On Azure |
|---|---|
| One Fargate task with all containers | One container app with all containers, always exactly one copy |
| ECS Express Mode for the address | Included: `https://NAME.….azurecontainerapps.io`, with HTTP redirected. No domain needed |
| A role | A managed identity |
| 2 vCPU, 8 GB, ARM | 3 vCPU, 6 GB, Intel. Azure sells memory only in this proportion, and has no ARM |
| Containers start in an order | Azure has no order. The API tries the migrations until PostgreSQL answers, which worked in the test for M9 |
| Password in the Parameter Store | A secret of the container app. Terraform keeps it in the state file on your PC, so that file is as secret as `.env` |

**The data is lost at the same moments as on AWS.** Azure's documentation is clear that it can also move a copy to
another machine at any time, and that its files are then gone. How often that happens isn't documented.

**AWS tables from Azure** would need stored AWS keys, so they aren't included. Each cloud reads its own tables.

### What it costs

East US 2, in USD, before tax and data transfer: **between $2.30 and $7.80 a day.** Azure charges less for the
processor while nothing happens, but PostgreSQL, Redis and the worker talk to each other all the time, so expect
the upper end. That is up to **$23 for three days, $54 for a week.** The first 16 hours or so of each month are
free. There is no charge for the load balancer. After removing it: nothing.

## Work

**Part A**

1. [ ] **Try it first,** as in M0: one sign-in for all three libraries, against a real storage account, for Delta,
   Iceberg and Parquet, also after the token has expired. The result goes into `docs/decisions/`. **If something
   doesn't work, this plan changes here**
2. [ ] **Addresses and sign-in:** Azure addresses in `storage/paths.py`, `storage/azure.py`, and Azure on the
   Status page
3. [ ] **Reading:** all pages for Delta, Iceberg and Parquet, error messages, `docs/azure-permissions.md`, and
   checks against Spark's answers. Then a release

**Part B**

4. [ ] **`infra/azure`:** container app, identity, budget. You run it, and we fix what doesn't work
5. [ ] **Check and write down:** `docs/azure.md`, and what differs in `docs/terraform.md`. Then a release

## How it is checked

- The checks of M9, by the same script, against the Azure address, including that nothing is left behind.
- Counts and rows of every test table in Azure equal Spark's answers.
- A made-up table whose metadata names another server: no token is sent there.
- With the rights to one container removed, the message says so.

## Not included

Managed databases, anything that writes, Google storage, Azure Government and China, sign-in with Microsoft
accounts, and the catalogs listed above.

## Not verified

- That one sign-in works for all three libraries (step 1)
- That a token can be replaced during a task that takes longer than it is valid
- That the included address has a certificate. The documentation says that HTTPS is always used, but not in one
  sentence that this includes the default address

## Decisions for you

1. **Part A before part B?** Recommended: yes. TableSleuth on Azure has little use before it can read tables there.
2. **Do you have an Azure subscription** where you can create a small storage account, and an app registration that
   may only read it? Step 1 needs both.
