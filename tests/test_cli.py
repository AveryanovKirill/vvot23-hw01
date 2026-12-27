import io
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import quote

import boto3
from moto import mock_aws

from photoarchive.archive import Archive, prefix
from photoarchive.cli import main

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

    def test_publish_permissions(self):
        def public_read(key):
            acl = self.s3.get_object_acl(Bucket=BUCKET, Key=key)
            return any(g["Permission"] == "READ" and
                       g["Grantee"].get("URI", "").endswith("/AllUsers")
                       for g in acl["Grants"])

        self.put("Moon")
        self.s3.put_object(Bucket=BUCKET, Key="other.txt", Body=b"private")
        with patch.object(self.s3, "put_bucket_policy") as policy:
            self.cli("mksite")
            self.cli("mksite")
            policy.assert_not_called()
        for key in ["index.html", "error.html", "album1.html", prefix("Moon") + "a.jpg"]:
            self.assertTrue(public_read(key), key)
        for key in ["other.txt", prefix("Moon") + ".album"]:
            self.assertFalse(public_read(key), key)
        self.assertEqual(self.cli("list"), "Moon\n")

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
