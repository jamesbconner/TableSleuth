# Your configuration

Git ignores everything here except this file.

- **`.pyiceberg.yaml`:** your Iceberg catalogs, in
  [PyIceberg's format](https://py.iceberg.apache.org/configuration/). Copy the one you already have.
- **`aws/` and `tables/`:** empty folders that are used until `AWS_CONFIG_DIR` and `LOCAL_TABLES_DIR`
  in `.env` name others.

The containers can read these folders but not change them. Use an AWS profile that may only
read: [docs/aws-permissions.md](../docs/aws-permissions.md) has a policy for one.
