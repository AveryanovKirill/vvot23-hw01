import os
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = "albums/"
MARKER = ".album"


class ArchiveError(Exception):
    pass


def is_photo(name):
    return "/" not in name and name.lower().endswith((".jpg", ".jpeg"))


def prefix(album):
    # Префикс исключает сегменты "." и ".." в адресе фотографии.
    return f"{ROOT}a-{album}/"


class Archive:
    def __init__(self, client, bucket):
        self.s3 = client
        self.bucket = bucket

    def keys(self, start):
        pages = self.s3.get_paginator("list_objects_v2")
        for page in pages.paginate(Bucket=self.bucket, Prefix=start):
            for item in page.get("Contents", []):
                yield item["Key"]

    def albums(self):
        names = []
        for key in self.keys(ROOT + "a-"):
            name, _, tail = key[len(ROOT) + 2:].partition("/")
            if name and tail == MARKER:
                names.append(name)
        return sorted(names, key=str.encode)

    def photos(self, album):
        start = prefix(album)
        files = [key[len(start):] for key in self.keys(start)]
        if MARKER not in files:
            raise ArchiveError(f"В фотоархиве нет альбома с именем {album}")
        return sorted(filter(is_photo, files), key=str.encode)

    def upload(self, album, directory):
        files = [p for p in Path(directory).iterdir()
                 if is_photo(p.name) and p.is_file() and not p.is_symlink()]
        if not files:
            raise ArchiveError("В каталоге нет фотографий")
        start = prefix(album)
        self.s3.put_object(Bucket=self.bucket, Key=start + MARKER, Body=b"")
        for path in files:
            self.s3.upload_file(str(path), self.bucket, start + path.name,
                                ExtraArgs={"ContentType": "image/jpeg"})

    def download(self, album, directory):
        folder = Path(directory)
        if not folder.is_dir() or not os.access(folder, os.W_OK | os.X_OK):
            raise ArchiveError("Каталог недоступен для записи")
        for name in self.photos(album):
            if Path(name).name != name or Path(name).drive:
                raise ArchiveError("Недопустимое имя файла")
            # При обрыве соединения исходный файл остаётся целым.
            with NamedTemporaryFile(dir=folder, delete=False) as fp:
                temp = Path(fp.name)
            try:
                self.s3.download_file(self.bucket, prefix(album) + name, str(temp))
                temp.replace(folder / name)
            finally:
                temp.unlink(missing_ok=True)

    def delete(self, album, photo):
        names = self.photos(album)
        if photo is not None:
            if photo not in names:
                raise ArchiveError(f"В альбоме нет фотографии с именем {photo}")
            names = [photo]
        else:
            names.append(MARKER)
        for name in names:
            self.s3.delete_object(Bucket=self.bucket, Key=prefix(album) + name)
