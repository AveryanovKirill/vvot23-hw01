import io
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from urllib.parse import quote

import boto3
from moto import mock_aws

from photoarchive.archive import Archive, prefix
from photoarchive.cli import main
from photoarchive.site import ALL_USERS, enable_public_read

BUCKET = "photos.example.org"


class Commands(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        env = patch.dict(os.environ, BUCKET=BUCKET, AWS_ACCESS_KEY_ID="test",
                         AWS_SECRET_ACCESS_KEY="test")
        env.start()
        self.addCleanup(env.stop)
        aws = mock_aws()
        aws.start()
        self.addCleanup(aws.stop)
        self.s3 = boto3.client("s3", region_name="us-east-1")
        self.s3.create_bucket(Bucket=BUCKET)
        client = patch("photoarchive.cli.connect", return_value=self.s3)
        client.start()
        self.addCleanup(client.stop)

    def cli(self, *args, error=False):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main(args)
        self.assertEqual(status, int(error), err.getvalue())
        self.assertEqual(out.getvalue() if error else err.getvalue(), "")
        if error:
            self.assertTrue(err.getvalue())
            return err.getvalue().strip()
        return out.getvalue()

    def put(self, album, filename="a.jpg", data=b"jpeg"):
        (self.root / filename).write_bytes(data)
        self.cli("upload", "--path", str(self.root), "--album", album)
        (self.root / filename).unlink()

    def read(self, key):
        return self.s3.get_object(Bucket=BUCKET, Key=key)["Body"].read().decode()

    def test_environment(self):
        for key in ["BUCKET", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"]:
            with patch.dict(os.environ, {key: ""}):
                self.assertEqual(self.cli("list", error=True), "Не заданы переменные окружения")

    def test_arguments(self):
        for args in [[], ["bad"], ["list", "--path", "."], ["upload"], ["list", "--album"],
                     ["delete", "--photo", "a.jpg"], ["mksite", "x"], ["list", "--album", ""],
                     ["list", "--album", "a/b"], ["list", "--album", "a", "--album", "b"]]:
            self.assertEqual(self.cli(*args, error=True), "Ошибка в аргументах")

    def test_empty(self):
        self.assertEqual(self.cli("list"), "")
        self.cli("mksite")
        self.assertIn("Фотоархив пустой.", self.read("index.html"))
        self.assertIn("Ошибка при доступе", self.read("error.html"))
        self.assertEqual(self.cli("list", "--album", "A", error=True),
                         "В фотоархиве нет альбома с именем A")

    def test_current_directory_and_extensions(self):
        before = Path.cwd()
        try:
            os.chdir(self.root)
            Path("sub").mkdir()
            Path("sub/hidden.jpg").touch()
            Path("text.png").touch()
            self.cli("upload", "--album", "A", error=True)
            names = ["б.JPEG", "z.jpg", "Q.jPeG", "я 1.JPG"]
            for name in names:
                Path(name).write_bytes(b"original")
            self.cli("upload", "--album", "A")
            self.assertEqual(self.cli("list", "--album", "A").splitlines(),
                             sorted(names, key=str.encode))
            Path(names[0]).write_bytes(b"old")
            self.cli("download", "--album", "A")
            self.assertEqual(Path(names[0]).read_bytes(), b"original")
        finally:
            os.chdir(before)

    def test_overwrite_and_independence(self):
        self.put("a", data=b"one")
        self.put("A", data=b"two")
        self.put("A", "B.JPG")
        self.put("A", data=b"three")
        self.assertEqual(self.cli("list"), "A\na\n")
        self.assertEqual(self.cli("list", "--album", "A"), "B.JPG\na.jpg\n")
        for album, expected in [("A", b"three"), ("a", b"one")]:
            self.cli("download", "--album", album, "--path", str(self.root))
            self.assertEqual((self.root / "a.jpg").read_bytes(), expected)

    def test_delete_last_and_republish(self):
        self.put("B")
        self.put("A")
        self.cli("mksite")
        self.assertIn("B", self.read("album2.html"))
        self.cli("delete", "--album", "B", "--photo", "a.jpg")
        self.assertEqual(self.cli("list", "--album", "B"), "")
        self.cli("delete", "--album", "A")
        self.cli("mksite")
        self.assertIn("Фотоальбом пустой.", self.read("album1.html"))
        self.assertNotIn("album2.html", list(Archive(self.s3, BUCKET).keys("")))
        self.cli("delete", "--album", "B")
        self.assertEqual(self.cli("list"), "")

    def test_escaping(self):
        album, name = 'А & "<#>"', "снег & 50% #.JpG"
        self.put(album, name)
        self.cli("mksite")
        self.assertIn("А &amp; &quot;&lt;#&gt;&quot;", self.read("index.html"))
        html = self.read("album1.html")
        self.assertIn(quote(prefix(album) + name), html)
        self.assertIn("снег &amp; 50% #.JpG", html)
        self.assertIn("Galleria.run", html)

    def test_config(self):
        self.cli("mksite")
        self.cli("mksite")
        website = self.s3.get_bucket_website(Bucket=BUCKET)
        self.assertEqual(website["IndexDocument"]["Suffix"], "index.html")
        self.assertEqual(website["ErrorDocument"]["Key"], "error.html")

    def test_bucket_read_without_changing_object_acls(self):
        self.put("Moon")
        original = self.s3.get_bucket_acl(Bucket=BUCKET)["Grants"]
        with patch.object(self.s3, "put_bucket_policy") as policy, \
                patch.object(self.s3, "put_object_acl") as per_object:
            self.cli("mksite")
            self.cli("mksite")
            policy.assert_not_called()
            per_object.assert_not_called()
        grants = self.s3.get_bucket_acl(Bucket=BUCKET)["Grants"]
        for grant in original:
            self.assertIn(grant, grants)
        public = [g["Permission"] for g in grants if g["Grantee"].get("URI") == ALL_USERS]
        self.assertEqual(public, ["READ"])
        self.assertEqual(self.cli("list"), "Moon\n")

    def test_empty_bucket_acl(self):
        client = Mock()
        client.get_bucket_acl.return_value = {"Grants": []}
        enable_public_read(client, BUCKET)
        client.put_bucket_acl.assert_called_once_with(Bucket=BUCKET, ACL="public-read")

    def test_existing_read_grant_is_not_duplicated(self):
        client = Mock()
        client.get_bucket_acl.return_value = {"Grants": [
            {"Grantee": {"Type": "Group", "URI": ALL_USERS}, "Permission": "READ"}
        ]}
        enable_public_read(client, BUCKET)
        client.put_bucket_acl.assert_not_called()

    def test_no_public_write(self):
        acl = {"Grants": [
            {"Grantee": {"Type": "Group", "URI": ALL_USERS}, "Permission": "WRITE"}
        ]}
        with patch.object(self.s3, "get_bucket_acl", return_value=acl):
            self.assertIn("публичные права", self.cli("mksite", error=True))

    def test_utf8_case_and_suffixes(self):
        for name in ("Я.jpg", "B.JPG", "b.jpg", "a.JpEg", "A.jpg"):
            self.put("Test", name)
        self.assertEqual(self.cli("list", "--album", "Test").splitlines(),
                         ["A.jpg", "B.JPG", "a.JpEg", "b.jpg", "Я.jpg"])
        self.cli("delete", "--album", "Test", "--photo", "A.jpg")
        self.assertIn("a.JpEg", self.cli("list", "--album", "Test"))

    def test_objects_starting_with_hyphens(self):
        self.put("--Море", "--фото.JPG")
        self.assertEqual(self.cli("list", "--album", "--Море"), "--фото.JPG\n")
        self.cli("delete", "--album", "--Море", "--photo", "--фото.JPG")
        self.assertEqual(self.cli("list"), "--Море\n")

    def test_renumber_and_keep_unrelated_page(self):
        self.s3.put_object(Bucket=BUCKET, Key="album-cover.html", Body=b"cover")
        for name in ("Я", "z", "A"):
            self.put(name)
        self.cli("mksite")
        self.assertIn('href="album3.html">Я</a>', self.read("index.html"))
        self.cli("delete", "--album", "z")
        self.cli("mksite")
        self.assertIn('href="album2.html">Я</a>', self.read("index.html"))
        self.assertIn('Фотоальбом "Я"', self.read("album2.html"))
        self.assertNotIn("album3.html", list(Archive(self.s3, BUCKET).keys("")))
        self.assertEqual(self.read("album-cover.html"), "cover")

    def test_failed_download_keeps_original(self):
        self.put("A")
        target = self.root / "a.jpg"
        target.write_bytes(b"old")
        with patch.object(self.s3, "download_file", side_effect=OSError("interrupted")):
            self.cli("download", "--album", "A", "--path", str(self.root), error=True)
        self.assertEqual(target.read_bytes(), b"old")
        self.assertEqual(list(self.root.iterdir()), [target])

    def test_errors(self):
        self.put("B")
        for command in ["upload", "download"]:
            self.cli(command, "--album", "B", "--path", str(self.root / "missing"), error=True)
        for command in ["download", "delete"]:
            self.cli(command, "--album", "b", error=True)
        self.cli("delete", "--album", "B", "--photo", "A.jpg", error=True)
        self.assertEqual(self.cli("list", "--album", "B"), "a.jpg\n")

    def test_pagination(self):
        archive = Archive(self.s3, BUCKET)
        with patch.object(self.s3, "get_paginator") as get:
            get.return_value.paginate.return_value = [
                {"Contents": [{"Key": "albums/a-X/.album"}]},
                {"Contents": [{"Key": "albums/a-Y/.album"}]},
            ]
            self.assertEqual(archive.albums(), ["X", "Y"])
