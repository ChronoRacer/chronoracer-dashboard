"""
The Auth0 client secret for the Chronoracer Kafka, read from Google Secret
Manager with the car service account's key (chronoracer-car@…, the JSON
Google hands out). The key only lets the car read that one secret
(chronoracer/infra/always-on/iam.tf), so the secret itself never has to sit
on the Pi: rotate it in Secret Manager and the car picks it up at the next
start.

Two HTTPS calls, no Google client libraries: a JWT signed with the key's RSA
private key buys a one-hour access token (RFC 7523), and that token reads
`versions/latest` of the secret through the Secret Manager REST API.
"""
import base64
import json
import time
import urllib.parse
import urllib.request
from typing import Callable, Optional

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

SCOPE = "https://www.googleapis.com/auth/cloud-platform"
ASSERTION_TTL_S = 600
HTTP_TIMEOUT_S = 10.0

# http(url, data=None, headers=None) -> parsed JSON; POST when data is given.
Http = Callable[..., dict]


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def sign_assertion(sa: dict, now: Optional[int] = None) -> str:
    """RS256 JWT for the service account `sa` (the parsed key file), good for
    ASSERTION_TTL_S from `now` (epoch seconds, default: the clock)."""
    now = int(time.time()) if now is None else int(now)
    header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claims = _b64url(json.dumps({
        "iss": sa["client_email"], "scope": SCOPE, "aud": sa["token_uri"],
        "iat": now, "exp": now + ASSERTION_TTL_S,
    }).encode())
    signing_input = f"{header}.{claims}".encode()
    key = serialization.load_pem_private_key(sa["private_key"].encode(), password=None)
    signature = key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    return f"{header}.{claims}.{_b64url(signature)}"


def _urllib_http(url: str, data: Optional[bytes] = None, headers: Optional[dict] = None) -> dict:
    req = urllib.request.Request(url, data=data, headers=headers or {}, method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_S) as resp:
        return json.load(resp)


def fetch_secret(key_path: str, project: str, secret: str, *, http: Http = _urllib_http) -> str:
    """The current value of `secret` in `project`, as text. Raises (OSError,
    urllib.error.HTTPError, KeyError, ValueError) on any failure; the caller
    decides whether to retry."""
    with open(key_path, encoding="utf-8") as f:
        sa = json.load(f)
    form = urllib.parse.urlencode({
        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
        "assertion": sign_assertion(sa),
    }).encode()
    token = http(sa["token_uri"], form, {"Content-Type": "application/x-www-form-urlencoded"})
    url = (f"https://secretmanager.googleapis.com/v1/projects/{project}"
           f"/secrets/{secret}/versions/latest:access")
    resp = http(url, None, {"Authorization": "Bearer " + token["access_token"]})
    return base64.b64decode(resp["payload"]["data"]).decode("utf-8")
