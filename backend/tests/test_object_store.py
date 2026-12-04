"""Signing, and the refusal to pretend a store exists.

The signature is checked against AWS's own published example rather than
against whatever this code happens to produce. A test that asserts the output
of the thing it is testing proves only that the code is deterministic, and a
wrong signature does not fail quietly — it fails with somebody's receipt in
hand, which is a bad moment to find out.
"""

import datetime
import hashlib

import pytest

from services import object_store


class TestTheSignature:
    """Two checks here are against AWS's own published vectors, and both are
    hash outputs — a value nobody can arrive at by reasoning about the code,
    so a match is real evidence rather than a tautology."""

    def test_the_signing_key_matches_aws_published_derivation(self):
        """AWS's documented example: secret wJalrXUtnFEMI/..., 20150830,
        us-east-1, iam. This pins the whole HMAC chain — AWS4 prefix, the
        order of date/region/service, and the aws4_request terminator."""
        assert object_store._signing_key(
            "wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY",
            "20150830", "us-east-1", "iam").hex() == (
            "c4afb1cc5771d871763a393e44b703571b55cc28424d1a5e86da6ed3c154a4b9")

    def test_the_canonical_request_matches_aws_published_example(self):
        """AWS's PUT Object example. The canonical request is where a signer
        actually goes wrong — header sorting, lower-casing, the blank query
        line, the trailing newline on the headers — and this pins every byte
        of it through its hash."""
        headers = {
            "date": "Fri, 24 May 2013 00:00:00 GMT",
            "host": "examplebucket.s3.amazonaws.com",
            "x-amz-content-sha256": hashlib.sha256(
                b"Welcome to Amazon S3.").hexdigest(),
            "x-amz-date": "20130524T000000Z",
            "x-amz-storage-class": "REDUCED_REDUNDANCY",
        }
        canonical = object_store.canonicalise(
            "PUT", "/test%24file.text",
            "".join(f"{k}:{headers[k]}\n" for k in sorted(headers)),
            ";".join(sorted(headers)),
            headers["x-amz-content-sha256"])
        assert hashlib.sha256(canonical.encode()).hexdigest() == (
            "9e0e90d9c76de8fa5b200d8c849cd5b8dc7a3be3951ddb7f6a76b4158342019d")

    def test_the_whole_signature_does_not_drift(self):
        """A regression pin, not an AWS vector: with the two above holding,
        this catches a change to the string-to-sign or the Authorization line."""
        out = object_store.signed_headers(
            "PUT", "/bucket/receipts/7/a.jpg", b"pretend-this-is-a-photo",
            "image/jpeg",
            now=datetime.datetime(2026, 12, 4, 9, 30, tzinfo=datetime.timezone.utc),
            access_key="AKIAEXAMPLE", secret_key="s3cr3t-example-key",
            host="acct.r2.cloudflarestorage.com")
        assert out["Authorization"] == (
            "AWS4-HMAC-SHA256 Credential=AKIAEXAMPLE/20261204/auto/s3/aws4_request, "
            "SignedHeaders=content-type;host;x-amz-content-sha256;x-amz-date, "
            "Signature=303c9430d1d596a3e2a770ccaf7f4c479930c0b24c574c899f583d"
            "9435bd139e")

    def test_it_names_the_headers_it_signed(self):
        out = object_store.signed_headers(
            "PUT", "/b/k.jpg", b"x", "image/jpeg",
            access_key="A", secret_key="S", host="h")
        assert ("SignedHeaders=content-type;host;x-amz-content-sha256;"
                "x-amz-date") in out["Authorization"]

    def test_the_payload_hash_is_of_the_payload(self):
        out = object_store.signed_headers(
            "PUT", "/b/k.jpg", b"hello", access_key="A", secret_key="S", host="h")
        assert out["x-amz-content-sha256"] == hashlib.sha256(b"hello").hexdigest()

    def test_an_empty_body_hashes_as_empty_rather_than_being_skipped(self):
        out = object_store.signed_headers(
            "GET", "/b/k.jpg", b"", access_key="A", secret_key="S", host="h")
        assert out["x-amz-content-sha256"] == hashlib.sha256(b"").hexdigest()

    def test_the_host_is_signed_but_not_sent_twice(self):
        """httpx sets Host itself; sending ours as well is how a signature
        that is correct on paper gets rejected on the wire."""
        out = object_store.signed_headers(
            "GET", "/b/k.jpg", b"", access_key="A", secret_key="S", host="h")
        assert "host" not in out
        assert "SignedHeaders=host" in out["Authorization"]

    def test_a_different_body_gives_a_different_signature(self):
        when = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
        kw = dict(access_key="A", secret_key="S", host="h", now=when)
        a = object_store.signed_headers("PUT", "/b/k", b"one", **kw)
        b = object_store.signed_headers("PUT", "/b/k", b"two", **kw)
        assert a["Authorization"] != b["Authorization"]

    def test_a_different_key_gives_a_different_signature(self):
        when = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
        kw = dict(access_key="A", secret_key="S", host="h", now=when)
        a = object_store.signed_headers("PUT", "/b/one", b"x", **kw)
        b = object_store.signed_headers("PUT", "/b/two", b"x", **kw)
        assert a["Authorization"] != b["Authorization"]


class TestThePath:
    def test_slashes_in_a_key_stay_slashes(self, monkeypatch):
        """They are structure, not data. Encoding them renames the object."""
        monkeypatch.setattr(object_store, "get_settings",
                            lambda: type("S", (), {"r2_bucket": "buck"})())
        assert object_store._path_for("receipts/7/a.jpg") == "/buck/receipts/7/a.jpg"

    def test_everything_else_in_a_segment_is_encoded(self, monkeypatch):
        monkeypatch.setattr(object_store, "get_settings",
                            lambda: type("S", (), {"r2_bucket": "buck"})())
        assert object_store._path_for("a b/c?d.jpg") == "/buck/a%20b/c%3Fd.jpg"


class TestWhenNothingIsConfigured:
    def _blank(self):
        return type("S", (), {"r2_account_id": None, "r2_access_key_id": None,
                              "r2_secret_access_key": None, "r2_bucket": None})()

    def test_it_says_so_rather_than_guessing(self, monkeypatch):
        monkeypatch.setattr(object_store, "get_settings", self._blank)
        assert object_store.is_configured() is False

    def test_three_of_four_is_not_configured(self, monkeypatch):
        """Discovering it on the first upload means discovering it with
        somebody's receipt in hand."""
        monkeypatch.setattr(object_store, "get_settings", lambda: type(
            "S", (), {"r2_account_id": "a", "r2_access_key_id": "b",
                      "r2_secret_access_key": "c", "r2_bucket": None})())
        assert object_store.is_configured() is False

    @pytest.mark.parametrize("call", [
        lambda: object_store.put("k", b"x", "image/jpeg"),
        lambda: object_store.get("k"),
        lambda: object_store.delete("k"),
    ])
    def test_every_operation_refuses_rather_than_failing_obscurely(
            self, monkeypatch, call):
        monkeypatch.setattr(object_store, "get_settings", self._blank)
        with pytest.raises(object_store.StorageNotConfigured):
            call()
