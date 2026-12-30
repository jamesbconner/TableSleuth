# Read-only access to AWS

TableSleuth never writes to a table. Give it an AWS profile that can't either, so that this doesn't
depend on TableSleuth alone. This policy lets it list and read tables. Replace `YOUR-BUCKET` with the
bucket that holds them, and leave out the parts you don't use.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "Glue",
      "Effect": "Allow",
      "Action": ["glue:GetDatabase", "glue:GetDatabases", "glue:GetTable", "glue:GetTables"],
      "Resource": "*"
    },
    {
      "Sid": "S3",
      "Effect": "Allow",
      "Action": ["s3:ListBucket", "s3:GetObject"],
      "Resource": ["arn:aws:s3:::YOUR-BUCKET", "arn:aws:s3:::YOUR-BUCKET/*"]
    },
    {
      "Sid": "S3Tables",
      "Effect": "Allow",
      "Action": ["s3tables:Get*", "s3tables:List*"],
      "Resource": "*"
    }
  ]
}
```

This policy has not been tried against AWS yet. If something is refused, the Status page says so and
the API's log names the missing permission.

Tables under Lake Formation, or encrypted with your own KMS key, also need a grant there, or
`kms:Decrypt` for that key.

## Using it

1. In the AWS console, create an IAM user or role with only this policy.
2. Add it to your AWS files as a profile, for example `tablesleuth`.
3. In `.env`, set `AWS_CONFIG_DIR` to the folder with those files and `AWS_PROFILE=tablesleuth`.
4. Restart with `uv run python make.py up`, then open the Status page.

Don't put access keys in `config/.pyiceberg.yaml`. Temporary ones expire there unnoticed.
