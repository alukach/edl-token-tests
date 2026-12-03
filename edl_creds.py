#!/usr/bin/env python3
"""AWS `credential_process` for NASA DAAC /s3credentials endpoints.

Env:
  EDL_DAAC        DAAC short name, e.g. ORNLDAAC (required, case-insensitive)
  EDL_TOKEN       EDL user token, or
  EDL_TOKEN_FILE  file holding the token (default /tmp/edl.token); "Bearer " prefix optional

`edl_creds.py --profile >> ~/.aws/config` prints one profile named `edl`; pick the DAAC with EDL_DAAC.
"""
import json, os, sys, urllib.error, urllib.request
from datetime import datetime

# Source: earthaccess-auth, src/earthaccess_auth/daac.py (SEDAC has no endpoint)
DAACS = {
    "NSIDC": "https://data.nsidc.earthdatacloud.nasa.gov/s3credentials",
    "GHRCDAAC": "https://data.ghrc.earthdata.nasa.gov/s3credentials",
    "PODAAC": "https://archive.podaac.earthdata.nasa.gov/s3credentials",
    "ASF": "https://sentinel1.asf.alaska.edu/s3credentials",
    "ORNLDAAC": "https://data.ornldaac.earthdata.nasa.gov/s3credentials",
    "LPDAAC": "https://data.lpdaac.earthdatacloud.nasa.gov/s3credentials",
    "GES_DISC": "https://data.gesdisc.earthdata.nasa.gov/s3credentials",
    "OBDAAC": "https://obdaac-tea.earthdatacloud.nasa.gov/s3credentials",
    "LAADS": "https://data.laadsdaac.earthdatacloud.nasa.gov/s3credentials",
    "ASDC": "https://data.asdc.earthdata.nasa.gov/s3credentials",
}


def convert(c):
    """DAAC response -> credential_process JSON."""
    return {
        "Version": 1,
        "AccessKeyId": c["accessKeyId"],
        "SecretAccessKey": c["secretAccessKey"],
        "SessionToken": c["sessionToken"],
        "Expiration": datetime.fromisoformat(c["expiration"]).isoformat(),
    }


def token():
    t = os.environ.get("EDL_TOKEN")
    if not t:
        with open(os.environ.get("EDL_TOKEN_FILE", "/tmp/edl.token")) as f:
            t = f.read()
    t = t.strip()
    return t.removeprefix("Bearer ").strip()


def profile():
    return f"[profile edl]\nregion = us-west-2\ncredential_process = {sys.executable} {os.path.abspath(__file__)}\n"


def main():
    if "--profile" in sys.argv:
        return print(profile())
    daac = os.environ.get("EDL_DAAC", "").upper()
    if daac not in DAACS:
        sys.exit(f"EDL_DAAC must be one of: {', '.join(DAACS)}")
    req = urllib.request.Request(DAACS[daac], headers={"Authorization": f"Bearer {token()}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print(json.dumps(convert(json.load(r))))
    except urllib.error.HTTPError as e:
        sys.exit(f"{daac} returned {e.code}: {e.read().decode(errors='replace')[:200]}")


if __name__ == "__main__":
    main()
