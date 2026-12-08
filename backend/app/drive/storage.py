import os
import re
import shutil
import time
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from typing import Protocol
from urllib.parse import quote
from uuid import uuid4

from fastapi.responses import FileResponse, RedirectResponse

from ..config import ROOT


class StorageProvider(Protocol):
    def put(self, key, stream): ...
    def open(self, key): ...
    def remove(self, key): ...
    def response(self, key, name, mime, inline): ...
    def keys(self): ...
    def health(self): ...


class LocalStorage:
    def __init__(self):
        self.root = Path(os.getenv("DRIVE_ROOT", ROOT / ".drive-storage")).resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)

    def path(self, key):
        if not re.fullmatch(r"[a-f0-9]{32}", key):
            raise ValueError("存储标识无效")
        return self.root / key

    def put(self, key, stream):
        temp = self.root / (uuid4().hex + ".tmp")
        try:
            with temp.open("xb") as out:
                shutil.copyfileobj(stream, out, 1024 * 1024)
            temp.replace(self.path(key))
        finally:
            temp.unlink(missing_ok=True)

    def open(self, key):
        return self.path(key).open("rb")

    def remove(self, key):
        self.path(key).unlink(missing_ok=True)

    def keys(self):
        for p in self.root.iterdir():
            if (
                re.fullmatch(r"[a-f0-9]{32}\.tmp", p.name)
                and p.stat().st_mtime < time.time() - 86400
            ):
                p.unlink(missing_ok=True)
            if re.fullmatch(r"[a-f0-9]{32}", p.name):
                yield p.name

    def health(self):
        return os.access(self.root, os.R_OK | os.W_OK)

    def response(self, key, name, mime, inline):
        return FileResponse(
            self.path(key),
            filename=name,
            media_type=mime,
            content_disposition_type="inline" if inline else "attachment",
        )


class S3Storage:
    prefix = "admin-drive/"

    def __init__(self):
        import boto3
        from botocore.config import Config

        self.client = boto3.client(
            "s3",
            endpoint_url=os.getenv("S3_ENDPOINT") or None,
            config=Config(signature_version="s3v4"),
        )
        self.bucket = os.environ["S3_BUCKET"]

    def args(self, key):
        return dict(Bucket=self.bucket, Key=self.prefix + key)

    def put(self, key, stream):
        self.client.upload_fileobj(stream, self.bucket, self.prefix + key)

    def open(self, key):
        return closing(self.client.get_object(**self.args(key))["Body"])

    def remove(self, key):
        self.client.delete_object(**self.args(key))

    def keys(self):
        for page in self.client.get_paginator("list_objects_v2").paginate(
            Bucket=self.bucket, Prefix=self.prefix
        ):
            for obj in page.get("Contents", []):
                key = obj["Key"][len(self.prefix) :]
                if re.fullmatch(r"[a-f0-9]{32}", key):
                    yield key

    def health(self):
        self.client.head_bucket(Bucket=self.bucket)
        return True

    def response(self, key, name, mime, inline):
        disposition = (
            ("inline" if inline else "attachment")
            + "; filename*=UTF-8''"
            + quote(name, safe="")
        )
        params = dict(
            **self.args(key),
            ResponseContentDisposition=disposition,
            ResponseContentType=mime,
            ResponseCacheControl="private, no-store",
        )
        return RedirectResponse(
            self.client.generate_presigned_url(
                "get_object", Params=params, ExpiresIn=60
            )
        )


@lru_cache
def storage() -> StorageProvider:
    return {"local": LocalStorage, "s3": S3Storage}[
        os.getenv("DRIVE_PROVIDER", "local")
    ]()
