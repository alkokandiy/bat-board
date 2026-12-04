"""Attachments: ownership, what may be stored, and the order of operations.

The store itself is faked throughout — these tests are about the rules, and a
test that needs a bucket is a test nobody runs. `test_object_store.py` covers
the signing against AWS's own vectors.

The bar: a receipt is a photo of somebody's spending. It must be unreachable
by anyone else, it must not quietly carry their location, and a failure must
never leave a row pointing at nothing.
"""

import io

import pytest

from services import attachment_service, object_store


class FakeStore(dict):
    """An object store in a dictionary. Records what it was asked to do."""

    def __init__(self):
        super().__init__()
        self.puts = []
        self.deletes = []
        self.fail_put = False

    def is_configured(self):
        return True

    def put(self, key, data, content_type):
        if self.fail_put:
            raise object_store.StorageError("the store said no")
        self.puts.append(key)
        self[key] = (data, content_type)

    def get(self, key):
        if key not in self:
            raise object_store.StorageError("not there")
        return self[key]

    def delete(self, key):
        self.deletes.append(key)
        self.pop(key, None)


@pytest.fixture
def store(monkeypatch):
    fake = FakeStore()
    for name in ("is_configured", "put", "get", "delete"):
        monkeypatch.setattr(object_store, name, getattr(fake, name))
    return fake


def _png(size=(10, 10), colour=(200, 30, 30)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, format="PNG")
    return buf.getvalue()


def _upload(client, h, data=None, name="receipt.png", content_type="image/png", **form):
    return client.post("/api/attachments", headers=h,
                       files={"file": (name, data if data is not None else _png(),
                                       content_type)},
                       data=form)


def _spend(client, h):
    acc = client.post("/api/finance/accounts", headers=h, json={
        "name": "Cash", "group": "cash", "currency": "UZS"}).json()
    return client.post("/api/finance/transactions", headers=h, json={
        "kind": "expense", "amount_minor": 4700000, "occurred_on": "2026-12-04",
        "from_account_id": acc["id"]}).json()


class TestWhenNoStoreIsSetUp:
    def test_the_app_says_so_instead_of_offering_a_camera(self, client, auth_headers):
        """An upload control that always fails is worse than none."""
        h = auth_headers("att_off1")
        assert client.get("/api/attachments/available",
                          headers=h).json()["available"] is False

    def test_an_upload_is_refused_cleanly(self, client, auth_headers):
        h = auth_headers("att_off2")
        assert _upload(client, h).status_code == 503


class TestUploading:
    def test_a_photo_can_be_attached_to_a_record(self, client, auth_headers, store):
        h = auth_headers("att_up1")
        txn = _spend(client, h)
        r = _upload(client, h, transaction_id=txn["id"])
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["transaction_id"] == txn["id"]
        assert body["url"] == f"/api/attachments/{body['id']}/file"
        assert len(store.puts) == 1

    def test_the_key_is_generated_not_taken_from_the_filename(self, client, auth_headers, store):
        """A filename is user input, and user input in a path is how one
        person's upload lands on another person's object."""
        h = auth_headers("att_key")
        _upload(client, h, name="../../etc/passwd.png")
        key = store.puts[0]
        assert ".." not in key and "passwd" not in key
        assert key.startswith("receipts/")

    def test_what_they_called_it_is_still_shown_back(self, client, auth_headers, store):
        h = auth_headers("att_name")
        body = _upload(client, h, name="lunch-receipt.png").json()
        assert body["original_name"] == "lunch-receipt.png"

    def test_a_path_in_the_filename_is_stripped(self, client, auth_headers, store):
        h = auth_headers("att_name2")
        body = _upload(client, h, name="/home/someone/secret/a.png").json()
        assert body["original_name"] == "a.png"

    def test_the_object_key_is_never_sent_to_the_browser(self, client, auth_headers, store):
        """A key on the wire is a key in a log, a bug report or a URL."""
        h = auth_headers("att_nokey")
        body = _upload(client, h).json()
        assert "object_key" not in body

    def test_a_file_can_be_attached_to_nothing_in_particular(self, client, auth_headers, store):
        h = auth_headers("att_loose")
        r = _upload(client, h)
        assert r.status_code == 201
        assert r.json()["transaction_id"] is None

    def test_a_caption_is_kept(self, client, auth_headers, store):
        h = auth_headers("att_cap")
        body = _upload(client, h, caption="the taxi one").json()
        assert body["caption"] == "the taxi one"


class TestWhatMayBeStored:
    @pytest.mark.parametrize("ctype", ["image/jpeg", "image/png", "image/webp",
                                       "application/pdf"])
    def test_the_formats_a_receipt_comes_in(self, client, auth_headers, store, ctype):
        h = auth_headers(f"att_ok_{ctype.split('/')[1]}")
        data = b"%PDF-1.4 pretend" if ctype == "application/pdf" else _png()
        assert _upload(client, h, data=data, content_type=ctype).status_code == 201

    @pytest.mark.parametrize("ctype", ["video/mp4", "text/html",
                                       "application/zip", "application/octet-stream"])
    def test_anything_else_is_refused(self, client, auth_headers, store, ctype):
        h = auth_headers(f"att_no_{ctype.split('/')[1]}")
        r = _upload(client, h, data=b"x" * 50, content_type=ctype)
        assert r.status_code == 400

    def test_an_empty_file_is_refused_rather_than_stored(self, client, auth_headers, store):
        h = auth_headers("att_empty")
        assert _upload(client, h, data=b"").status_code == 400
        assert store.puts == []

    def test_something_far_too_large_is_refused(self, client, auth_headers, store):
        h = auth_headers("att_big")
        huge = b"\x89PNG\r\n\x1a\n" + b"0" * (attachment_service.MAX_UPLOAD_BYTES + 1)
        assert _upload(client, h, data=huge).status_code == 400
        assert store.puts == []


class TestTheNormalising:
    def test_a_big_photo_is_shrunk_rather_than_stored_whole(self):
        data = _png(size=(4000, 3000))
        out, ctype = attachment_service.normalise_image(data, "image/png")
        from PIL import Image
        assert max(Image.open(io.BytesIO(out)).size) <= attachment_service.MAX_EDGE_PX
        assert ctype == "image/jpeg"
        assert len(out) < len(data)

    def test_a_small_photo_is_not_blown_up(self):
        out, _ = attachment_service.normalise_image(_png(size=(50, 40)), "image/png")
        from PIL import Image
        assert Image.open(io.BytesIO(out)).size == (50, 40)

    def test_re_encoding_drops_the_exif_block_entirely(self):
        """A phone photo's EXIF carries the GPS coordinates of where it was
        taken. Nobody attaching a receipt is consenting to store that."""
        from PIL import Image
        buf = io.BytesIO()
        img = Image.new("RGB", (300, 200), (10, 20, 30))
        # A real EXIF block, with something in it that must not survive.
        exif = Image.Exif()
        exif[271] = "SecretCameraMake"
        img.save(buf, format="JPEG", exif=exif)
        before = buf.getvalue()
        assert b"SecretCameraMake" in before

        after, _ = attachment_service.normalise_image(before, "image/jpeg")
        assert b"SecretCameraMake" not in after

    def test_a_photo_taken_sideways_is_stored_the_right_way_up(self):
        """Phones record orientation in EXIF rather than rotating the pixels.
        Re-encoding throws the EXIF away, so the rotation has to be applied
        to the pixels first — otherwise every photo taken in portrait is
        stored on its side and the receipt is unreadable."""
        from PIL import Image
        buf = io.BytesIO()
        wide = Image.new("RGB", (120, 60), (90, 90, 90))
        exif = Image.Exif()
        exif[274] = 6                 # "rotate 90° clockwise to display"
        wide.save(buf, format="JPEG", exif=exif)

        out, _ = attachment_service.normalise_image(buf.getvalue(), "image/jpeg")
        assert Image.open(io.BytesIO(out)).size == (60, 120)

    def test_a_pdf_is_passed_through_untouched(self):
        """It is already a document; re-encoding it would be destructive.

        Pillow cannot open a PDF either, so the early return and the failure
        path agree — the guard is here to say so, not to change the answer.
        """
        data = b"%PDF-1.4 pretend"
        out, ctype = attachment_service.normalise_image(data, "application/pdf")
        assert out == data and ctype == "application/pdf"

    def test_something_pillow_cannot_read_is_stored_as_it_came(self):
        data = b"\x00\x01 not really an image"
        out, ctype = attachment_service.normalise_image(data, "image/heic")
        assert out == data and ctype == "image/heic"


class TestOwnership:
    def test_one_person_cannot_fetch_anothers_receipt(self, client, auth_headers, store):
        h1, h2 = auth_headers("att_own1"), auth_headers("att_own2")
        mine = _upload(client, h1).json()
        r = client.get(f"/api/attachments/{mine['id']}/file", headers=h2)
        assert r.status_code == 404

    def test_one_person_cannot_delete_anothers_receipt(self, client, auth_headers, store):
        h1, h2 = auth_headers("att_own3"), auth_headers("att_own4")
        mine = _upload(client, h1).json()
        assert client.delete(f"/api/attachments/{mine['id']}",
                             headers=h2).status_code == 404
        assert client.get(f"/api/attachments/{mine['id']}/file",
                          headers=h1).status_code == 200

    def test_a_file_cannot_be_attached_to_anothers_record(self, client, auth_headers, store):
        """It would disclose the receipt to them."""
        h1, h2 = auth_headers("att_own5"), auth_headers("att_own6")
        txn = _spend(client, h1)
        r = _upload(client, h2, transaction_id=txn["id"])
        assert r.status_code == 400
        assert store.puts == []

    def test_listing_a_records_receipts_is_scoped_to_the_owner(self, client, auth_headers, store):
        h1, h2 = auth_headers("att_own7"), auth_headers("att_own8")
        txn = _spend(client, h1)
        _upload(client, h1, transaction_id=txn["id"])
        assert len(client.get(f"/api/attachments/transaction/{txn['id']}",
                              headers=h1).json()) == 1
        assert client.get(f"/api/attachments/transaction/{txn['id']}",
                          headers=h2).json() == []

    def test_signing_out_is_enough_to_lose_access(self, client, store, auth_headers):
        h = auth_headers("att_anon")
        mine = _upload(client, h).json()
        assert client.get(f"/api/attachments/{mine['id']}/file").status_code == 401


class TestFetching:
    def test_it_returns_the_bytes_that_were_stored(self, client, auth_headers, store):
        h = auth_headers("att_fetch")
        body = _upload(client, h).json()
        r = client.get(f"/api/attachments/{body['id']}/file", headers=h)
        assert r.status_code == 200
        assert r.content == store[store.puts[0]][0]

    def test_it_is_never_cached_in_a_shared_cache(self, client, auth_headers, store):
        """It is somebody's spending; a proxy holding it would serve it on."""
        h = auth_headers("att_cache")
        body = _upload(client, h).json()
        r = client.get(f"/api/attachments/{body['id']}/file", headers=h)
        assert "private" in r.headers["cache-control"]

    def test_it_opens_rather_than_landing_in_downloads(self, client, auth_headers, store):
        h = auth_headers("att_inline")
        body = _upload(client, h).json()
        r = client.get(f"/api/attachments/{body['id']}/file", headers=h)
        assert r.headers["content-disposition"].startswith("inline")

    def test_one_that_is_not_there_is_a_404(self, client, auth_headers, store):
        h = auth_headers("att_404")
        assert client.get("/api/attachments/987654/file", headers=h).status_code == 404


class TestWhenTheStoreFails:
    def test_no_row_is_written_if_the_bytes_were_not_stored(self, client, auth_headers, store):
        """A row pointing at nothing is, to its owner, a lost receipt."""
        h = auth_headers("att_fail")
        store.fail_put = True
        txn = _spend(client, h)
        r = _upload(client, h, transaction_id=txn["id"])
        assert r.status_code == 502
        store.fail_put = False
        assert client.get(f"/api/attachments/transaction/{txn['id']}",
                          headers=h).json() == []


class TestRemoving:
    def test_it_goes_from_the_record_and_from_the_store(self, client, auth_headers, store):
        h = auth_headers("att_del")
        body = _upload(client, h).json()
        key = store.puts[0]
        assert client.delete(f"/api/attachments/{body['id']}",
                             headers=h).status_code == 204
        assert client.get(f"/api/attachments/{body['id']}/file",
                          headers=h).status_code == 404
        assert key in store.deletes

    def test_deleting_the_record_takes_its_receipts_with_it(self, client, auth_headers, store):
        h = auth_headers("att_cascade")
        txn = _spend(client, h)
        _upload(client, h, transaction_id=txn["id"])
        client.delete(f"/api/finance/transactions/{txn['id']}", headers=h)
        assert client.get(f"/api/attachments/transaction/{txn['id']}",
                          headers=h).json() == []
