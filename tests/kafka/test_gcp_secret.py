"""
backend.kafka.gcp_secret: the car reads the Auth0 client secret for the
Chronoracer Kafka from Google Secret Manager with the car service account's
key (chronoracer-car@…), so the secret itself never sits on the Pi. Pure
urllib + cryptography: a signed JWT for a Google access token, then one
Secret Manager REST call. No Google client libraries.
"""
import base64
import json
import time

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from backend.kafka.gcp_secret import fetch_secret, sign_assertion


@pytest.fixture(scope="module")
def sa_key():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption())
    sa = {"type": "service_account", "project_id": "chronoracer",
          "client_email": "chronoracer-car@chronoracer.iam.gserviceaccount.com",
          "private_key": pem.decode(), "token_uri": "https://oauth2.googleapis.com/token"}
    return sa, key.public_key()


def _b64url_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def test_assertion_is_rs256_jwt_signed_by_the_key_for_the_token_endpoint(sa_key):
    sa, pub = sa_key
    jwt = sign_assertion(sa, now=1_700_000_000)
    head, claims, sig = jwt.split(".")
    assert json.loads(_b64url_decode(head)) == {"alg": "RS256", "typ": "JWT"}
    pub.verify(_b64url_decode(sig), f"{head}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())
    body = json.loads(_b64url_decode(claims))
    assert body["iss"] == sa["client_email"]
    assert body["aud"] == sa["token_uri"]
    assert body["scope"] == "https://www.googleapis.com/auth/cloud-platform"
    assert body["iat"] == 1_700_000_000 and body["exp"] == 1_700_000_000 + 600


def test_fetch_secret_exchanges_the_assertion_and_reads_the_latest_version(sa_key, tmp_path):
    sa, pub = sa_key
    key_path = tmp_path / "car-sa.json"
    key_path.write_text(json.dumps(sa))
    calls = []

    def http(url, data=None, headers=None):
        calls.append((url, data, headers or {}))
        if url == sa["token_uri"]:
            assert headers["Content-Type"] == "application/x-www-form-urlencoded"
            fields = dict(p.split("=", 1) for p in data.decode().split("&"))
            assert fields["grant_type"] == "urn%3Aietf%3Aparams%3Aoauth%3Agrant-type%3Ajwt-bearer"
            head, claims, sig = fields["assertion"].split(".")
            pub.verify(_b64url_decode(sig), f"{head}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())
            return {"access_token": "ya29.tok", "expires_in": 3599}
        return {"name": "projects/585760075678/secrets/chronoracer-okta-oauth/versions/1",
                "payload": {"data": base64.b64encode(b"s3cret-value").decode()}}

    secret = fetch_secret(str(key_path), "chronoracer", "chronoracer-okta-oauth", http=http)

    assert secret == "s3cret-value"
    url, data, headers = calls[1]
    assert url == ("https://secretmanager.googleapis.com/v1/projects/chronoracer"
                   "/secrets/chronoracer-okta-oauth/versions/latest:access")
    assert data is None
    assert headers["Authorization"] == "Bearer ya29.tok"


def test_fetch_secret_lets_a_network_error_propagate(sa_key, tmp_path):
    sa, _ = sa_key
    key_path = tmp_path / "car-sa.json"
    key_path.write_text(json.dumps(sa))

    def http(url, data=None, headers=None):
        raise OSError("no route to host")

    with pytest.raises(OSError, match="no route"):
        fetch_secret(str(key_path), "chronoracer", "chronoracer-okta-oauth", http=http)


def test_sign_assertion_defaults_to_now(sa_key):
    sa, _ = sa_key
    before = int(time.time())
    body = json.loads(_b64url_decode(sign_assertion(sa).split(".")[1]))
    assert before <= body["iat"] <= int(time.time())
