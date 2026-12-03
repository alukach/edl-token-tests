from edl_creds import convert, profile
out = convert({"accessKeyId": "A", "secretAccessKey": "S", "sessionToken": "T",
               "expiration": "2026-12-03 20:09:49+00:00"})
assert out == {"Version": 1, "AccessKeyId": "A", "SecretAccessKey": "S",
               "SessionToken": "T", "Expiration": "2026-12-03T20:09:49+00:00"}
print("ok")
p = profile()
assert "[profile edl]" in p and "EDL_DAAC" not in p
print("ok")
