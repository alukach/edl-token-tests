# EDL Token Tests

A playground to test ways to exchange an Earthdata Login (EDL) token for temporary AWS credentials.

The goal: a pipeline uses standard AWS SDK configuration. The SDK exchanges the token for credentials
and renews them. Your code, and tools such as boto3, AWS CLI, GDAL, s3fs and obstore, need no auth code.

This repository is for experiments. Each workflow is a small, separate piece of code.

## Workflows

| # | Workflow | Code | Status |
|---|---|---|---|
| 1 | [EKS Technique](#workflow-1-the-eks-technique): local shim and the SDK container credential provider | `shim.py` | Works with AWS CLI. One DAAC tested. |
| 2 | [`credential_process`](#workflow-2-credential_process): a command that the SDK runs | `edl_creds.py` | Works with AWS CLI. One DAAC tested. |

Which tools work with each workflow is not fully tested. See [Test status](#test-status).

## Background

### Why not IAM OIDC federation?

We cannot use EDL as an IAM identity provider. EDL is not OIDC compliant, and it does not offer id tokens.
An EDL user token is an RS256 JWT, but its `iss` claim is the text `Earthdata Login` (not an HTTPS URL).
It has no `aud` or `sub` claim, and EDL has no discovery document or JWKS.
So `AssumeRoleWithWebIdentity` and `AWS_WEB_IDENTITY_TOKEN_FILE` cannot use EDL tokens.
The workflows below use the DAAC endpoints instead.

### The DAAC `/s3credentials` endpoints

Each NASA DAAC runs an `/s3credentials` endpoint. It accepts `Authorization: Bearer <EDL token>`
and returns temporary AWS credentials. The DAAC URLs are in `edl_creds.py`.
Their source is [earthaccess-auth](https://github.com/earthaccess-dev/earthaccess-auth/blob/main/src/earthaccess_auth/daac.py).

Limits:

- Credentials last 1 hour.
- Credentials work only from AWS region us-west-2. Outside the region, S3 returns `AccessDenied`.
- Credentials cover only the buckets of one DAAC.
- The response uses camelCase keys: `accessKeyId`, `secretAccessKey`, `sessionToken`, `expiration`.

## Shared setup

### Requirements

- Python 3.
- AWS CLI v2 or another AWS SDK.
- An EDL user token. Create it at <https://urs.earthdata.nasa.gov> under "Generate Token".
- A compute resource in us-west-2 to read data.

### Write the token to a file

For workflow 1, the file must contain exactly `Bearer <token>`. It must not contain a newline.
The SDK sends the file content as the `Authorization` header.
A newline gives the error `Auth token value is not a legal header value`.

```bash
printf 'Bearer %s' "$EDL_TOKEN" > /tmp/edl.token
chmod 600 /tmp/edl.token
```

To remove a newline from an existing file that already starts with `Bearer `:

```bash
tr -d '\r\n' < /tmp/edl.token > /tmp/edl.token.new && mv /tmp/edl.token.new /tmp/edl.token
```

Do not print the token or put it in a shell history or a log.
Workflow 2 accepts a file with or without the `Bearer ` prefix and newline.

### Renew the token

An EDL user token lasts 60 days. A user can have at most 2 tokens.
Before the token expires, send this request:

```bash
curl -s -X POST -H "Authorization: Bearer $EDL_TOKEN" \
  https://urs.earthdata.nasa.gov/api/users/renew_token
```

The old token stops working. Write the new token to the file without a trailing newline.
Write to a temporary file, then `mv` it over the token file. This stops the SDK from reading a partial file.

### Test a workflow

The SDK checks `~/.aws/credentials` and `~/.aws/config` before the container provider.
A default profile there hides workflow 1.
To test, turn these files off for one command:

```bash
AWS_SHARED_CREDENTIALS_FILE=/dev/null AWS_CONFIG_FILE=/dev/null aws s3 ls s3://...
```

In daily use, use a dedicated profile or environment variables only.
Set `AWS_REGION=us-west-2`. This stops slow region lookups.

From a laptop (outside us-west-2), `AccessDenied` with an explicit deny means the workflow works.
The SDK got the credentials. The bucket policy rejected the region.
To confirm a real result, run the command from us-west-2.

To read the first bytes of a file, use a byte range.
This needs only `GetObject`. It does not need list permission.

```bash
aws s3api get-object \
  --bucket ornl-cumulus-prod-protected \
  --key gedi/GEDI_L4A_AGB_Density_V2_1/data/<file-name> \
  --range bytes=0-1023 /tmp/head.bin
```

## Workflow 1: The EKS Technique

The name comes from Amazon EKS. EKS gives credentials to pods with the same SDK feature:
the *container credential provider*.

### How it works

1. You keep an EDL token in a file.
2. A small local server (the *shim*, `shim.py`) reads the token from each request.
3. The shim sends the token to a DAAC `/s3credentials` endpoint.
4. The DAAC returns temporary AWS credentials.
5. The shim gives the credentials to the SDK in the format the SDK expects.
6. The SDK asks the shim for new credentials before the old ones expire.

The SDK reads the token file again each time it gets credentials.
To change the token, write the new token to the file. You do not restart anything.

### Why you need the shim

The SDK cannot call a DAAC directly. There are two reasons:

- The SDK only calls these hosts for container credentials:
  `localhost`, a loopback address, `169.254.170.2`, `169.254.170.23`, `fd00:ec2::23`.
  A DAAC host gives the error `Unsupported host`.
- The DAAC uses `accessKeyId`, `secretAccessKey`, `sessionToken` and `expiration`.
  The SDK needs `AccessKeyId`, `SecretAccessKey`, `Token` and `Expiration`.

The shim runs on `127.0.0.1`. It fixes both problems.

### Run it

Write the token file (see [Shared setup](#write-the-token-to-a-file)). Then start the shim.
Give it the `/s3credentials` URL of the DAAC. The port is optional. The default is 8080.

```bash
python3 shim.py https://data.ornldaac.earthdata.nasa.gov/s3credentials &
```

Test the shim. The reply is JSON, and `AccessKeyId` starts with `ASIA`:

```bash
curl -s -H "Authorization: $(cat /tmp/edl.token)" http://127.0.0.1:8080/
```

Set the environment variables. Put each `export` on its own line.
A variable that is not exported does not reach `aws`.

```bash
export AWS_CONTAINER_CREDENTIALS_FULL_URI=http://127.0.0.1:8080/
export AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE=/tmp/edl.token
export AWS_REGION=us-west-2
```

Call AWS commands. boto3 needs no extra code.

```bash
aws s3 ls s3://ornl-cumulus-prod-protected/gedi/GEDI_L4A_AGB_Density_V2_1/data/
```

```python
import boto3
s3 = boto3.client("s3")
s3.get_object(Bucket="...", Key="...", Range="bytes=0-1023")
```

### Troubleshooting

| Message | Cause | Action |
|---|---|---|
| `Unable to locate credentials` | The variables are not exported. | Use `export`, one per line. |
| `Auth token value is not a legal header value` | The token file has a newline. | Remove the newline. |
| `401` or `HTTP Basic: Access denied` | The header is missing, or the token is not valid. | Check the token file. Check that it starts with `Bearer `. |
| `Unsupported host` | `AWS_CONTAINER_CREDENTIALS_FULL_URI` points to a DAAC. | Point it to `http://127.0.0.1:8080/`. |
| `Connection refused` | The shim is not running. | Start the shim. |
| `AccessDenied` from a laptop | The credentials work only in us-west-2. | Run from us-west-2. |

### Not done yet

- The shim does not cache credentials. It calls the DAAC for each request.
- The shim serves one DAAC. It has no routing by path (for example `/ornldaac`).
- The shim has no timeout and no log control.
- The shim does not reject a request that has no `Authorization` header.

## Workflow 2: `credential_process`

`edl_creds.py` does the same job as the shim, but with no server.
The AWS CLI runs it when it needs credentials. It uses only the Python standard library.
The script prints the JSON that `credential_process` expects:
`Version`, `AccessKeyId`, `SecretAccessKey`, `SessionToken`, `Expiration`.

### Run it

Choose the DAAC with `EDL_DAAC`. Names come from earthaccess-auth: `NSIDC`, `GHRCDAAC`, `PODAAC`, `ASF`,
`ORNLDAAC`, `LPDAAC`, `GES_DISC`, `OBDAAC`, `LAADS`, `ASDC`. The name is not case-sensitive.
The script reads the token from `EDL_TOKEN`, or from `EDL_TOKEN_FILE` (default `/tmp/edl.token`).

To make the AWS profile (one profile for all DAACs):

```bash
python3 edl_creds.py --profile >> ~/.aws/config
export EDL_DAAC=ORNLDAAC
AWS_PROFILE=edl aws s3 ls s3://ornl-cumulus-prod-protected/...
```

The profile is named `edl`. It does not set `EDL_DAAC`. The SDK passes your environment to the script,
so the script uses the `EDL_DAAC` of the shell. To change DAAC, change `EDL_DAAC`.
An SDK client that is already running keeps its credentials until they expire.
The profile contains the absolute paths of the Python interpreter and of `edl_creds.py`.
If you move the script, make the profile again.

To write the profile by hand:

```ini
[profile edl]
region = us-west-2
credential_process = python3 /path/to/edl_creds.py
```

### Install in AWS CloudShell

Open CloudShell in us-west-2. The credentials work only in that region.

```bash
mkdir -p ~/edl && curl -fsSL https://raw.githubusercontent.com/alukach/edl-token-tests/main/edl_creds.py -o ~/edl/edl_creds.py
mkdir -p ~/.aws && python3 ~/edl/edl_creds.py --profile >> ~/.aws/config
read -rs EDL_TOKEN && export EDL_TOKEN   # hidden input: the token stays out of shell history
export EDL_DAAC=ORNLDAAC
aws --profile edl s3 ls s3://ornl-cumulus-prod-protected/...
```

Use `--profile edl`. CloudShell sets its own credentials in the environment.
The flag makes the CLI use the `edl` profile instead.
Files in your home directory persist. Exported variables do not. Enter the token again in each new session.
This install is not tested in CloudShell.

### Check the code

```bash
python3 test_edl_creds.py
```

### Not done yet

- The script does not cache credentials. The SDK runs it for each CLI command, and it calls the DAAC each time.
- Only ORNLDAAC is tested. The other DAAC URLs come from the earthaccess-auth list.

## Test status

| Tool | Workflow 1 | Workflow 2 |
|---|---|---|
| AWS CLI v2 | Tested (laptop: reaches S3, in-region `AccessDenied`) | Tested (same) |
| boto3 | Not tested | Not tested |
| GDAL `/vsis3/` | Not tested | Not tested |
| s3fs | Not tested | Not tested |
| obstore | Not tested | Not tested |
| Read from us-west-2 | Not tested | Not tested |
| Credential refresh near expiry | Not tested | Not tested |
