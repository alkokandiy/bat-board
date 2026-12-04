"""The one place in this app that knows where a file is kept.

Everything that stores or fetches a file goes through here. That is the whole
design: the bucket is Cloudflare R2 today, and when it is something else the
change is this module and nothing above it.

**Why the requests are signed by hand.** R2 speaks the S3 API, and the usual
client for that is boto3 — about eighty megabytes of dependency for four
operations. AWS Signature V4 is a published, stable algorithm, and the
implementation below is checked against AWS's own documented test vector, so
the signing is proven rather than hoped for.

**Why nothing here knows about users.** Ownership is a database question,
answered in `attachment_service` before a key ever reaches this module. A
store that decides who may read what is a second permission system, and two
permission systems eventually disagree.
"""

import datetime
import hashlib
import hmac
from typing import Optional, Tuple
from urllib.parse import quote

import httpx

from config import get_settings

_ALGORITHM = "AWS4-HMAC-SHA256"
_REGION = "auto"          # R2 has one region and calls it this
_SERVICE = "s3"
_TIMEOUT = 30.0


class StorageError(RuntimeError):
    """The store refused or could not be reached. Never swallowed."""


class StorageNotConfigured(StorageError):
    """No bucket is set up. The feature is dormant, not broken."""


def is_configured() -> bool:
    """True only when ALL four values are present.

    Three out of four is not a working store, and discovering that on the
    first upload means discovering it with somebody's receipt in hand.
    """
    s = get_settings()
    return all((s.r2_account_id, s.r2_access_key_id,
                s.r2_secret_access_key, s.r2_bucket))


def _endpoint() -> str:
    return f"https://{get_settings().r2_account_id}.r2.cloudflarestorage.com"


def _host() -> str:
    return f"{get_settings().r2_account_id}.r2.cloudflarestorage.com"


def _sign(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def _signing_key(secret: str, stamp: str, region: str, service: str) -> bytes:
    k = _sign(f"AWS4{secret}".encode("utf-8"), stamp)
    k = _sign(k, region)
    k = _sign(k, service)
    return _sign(k, "aws4_request")


def signed_headers(method: str, path: str, payload: bytes,
                   content_type: Optional[str] = None,
                   *, now: Optional[datetime.datetime] = None,
                   access_key: Optional[str] = None,
                   secret_key: Optional[str] = None,
                   host: Optional[str] = None,
                   region: str = _REGION,
                   service: str = _SERVICE,
                   extra_headers: Optional[dict] = None) -> dict:
    """AWS Signature V4 for one request. Separated out so it can be tested.

    `path` is the already-encoded absolute path, e.g. "/bucket/key.jpg". The
    canonical query string is empty because every call here addresses one
    object by its key; a signer that silently ignored a query string would be
    a trap for whoever adds the first listing call.

    The arguments after `now` exist only so the test can drive AWS's published
    example through it; nothing in the app passes them.
    """
    access_key = access_key or get_settings().r2_access_key_id
    secret_key = secret_key or get_settings().r2_secret_access_key
    host = host or _host()
    now = now or datetime.datetime.now(datetime.timezone.utc)

    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    stamp = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(payload or b"").hexdigest()

    headers = {
        "host": host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    if content_type:
        headers["content-type"] = content_type
    if extra_headers:
        headers.update({k.lower(): v for k, v in extra_headers.items()})

    # The canonical request: every byte of it must match what the server
    # reconstructs, which is why the headers are sorted and lower-cased here
    # rather than wherever they happened to be built.
    signed = ";".join(sorted(headers))
    canonical_headers = "".join(
        f"{k}:{headers[k].strip()}\n" for k in sorted(headers))
    canonical_request = canonicalise(
        method, path, canonical_headers, signed, payload_hash)

    scope = f"{stamp}/{region}/{service}/aws4_request"
    to_sign = "\n".join([
        _ALGORITHM, amz_date, scope,
        hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
    ])
    signature = hmac.new(_signing_key(secret_key, stamp, region, service),
                         to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    out = {k: v for k, v in headers.items() if k != "host"}
    out["Authorization"] = (
        f"{_ALGORITHM} Credential={access_key}/{scope}, "
        f"SignedHeaders={signed}, Signature={signature}")
    return out


def canonicalise(method: str, path: str, canonical_headers: str,
                 signed: str, payload_hash: str) -> str:
    """The canonical request, as AWS specifies it:

        <method>\n<path>\n<query>\n<headers>\n<signed>\n<payload hash>

    The empty line is the canonical query string. Every call in this module
    addresses one object by its key, so there is never a query to canonicalise
    — but a signer that silently dropped one would be a trap for whoever adds
    the first listing call, which is why this is a named function with the
    gap visible rather than a "" buried in a join.
    """
    return "\n".join([method, path, "", canonical_headers, signed, payload_hash])


def _path_for(key: str) -> str:
    # Each segment is encoded separately: the slashes in a key are structure,
    # not data, and encoding them turns one object into a differently-named one.
    encoded = "/".join(quote(part, safe="") for part in key.split("/"))
    return f"/{get_settings().r2_bucket}/{encoded}"


def put(key: str, data: bytes, content_type: str) -> None:
    if not is_configured():
        raise StorageNotConfigured("No object store is configured")
    path = _path_for(key)
    headers = signed_headers("PUT", path, data, content_type)
    try:
        r = httpx.put(f"{_endpoint()}{path}", content=data,
                      headers=headers, timeout=_TIMEOUT)
    except httpx.HTTPError as exc:
        raise StorageError(f"The store could not be reached: {exc}") from exc
    if r.status_code >= 300:
        raise StorageError(f"The store refused the file ({r.status_code})")


def get(key: str) -> Tuple[bytes, str]:
    if not is_configured():
        raise StorageNotConfigured("No object store is configured")
    path = _path_for(key)
    headers = signed_headers("GET", path, b"")
    try:
        r = httpx.get(f"{_endpoint()}{path}", headers=headers, timeout=_TIMEOUT)
    except httpx.HTTPError as exc:
        raise StorageError(f"The store could not be reached: {exc}") from exc
    if r.status_code >= 300:
        raise StorageError(f"The store would not return the file ({r.status_code})")
    return r.content, r.headers.get("content-type", "application/octet-stream")


def delete(key: str) -> None:
    if not is_configured():
        raise StorageNotConfigured("No object store is configured")
    path = _path_for(key)
    headers = signed_headers("DELETE", path, b"")
    try:
        r = httpx.delete(f"{_endpoint()}{path}", headers=headers, timeout=_TIMEOUT)
    except httpx.HTTPError as exc:
        raise StorageError(f"The store could not be reached: {exc}") from exc
    # 404 is success here: the point was for the object to be gone.
    if r.status_code >= 300 and r.status_code != 404:
        raise StorageError(f"The store would not delete the file ({r.status_code})")
