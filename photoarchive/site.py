import json
import re
from html import escape
from urllib.parse import quote

from botocore.exceptions import ClientError

from .archive import prefix

GALLERIA = "https://cdnjs.cloudflare.com/ajax/libs/galleria/1.6.1"
LIBRARIES = f"""<link rel="stylesheet" type="text/css" href="{GALLERIA}/themes/classic/galleria.classic.min.css" />
<style>.galleria {{ width: 960px; height: 540px; background: #000 }}</style>
<script src="https://ajax.googleapis.com/ajax/libs/jquery/3.6.0/jquery.min.js"></script>
<script src="{GALLERIA}/galleria.min.js"></script>
<script src="{GALLERIA}/themes/classic/galleria.classic.min.js"></script>"""
BACK = '<p>Вернуться на <a href="index.html">главную страницу</a> фотоархива</p>'
RUN = "<script>(function () { Galleria.run('.galleria'); }());</script>"


def page(title, heading, body, head=""):
    return f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<title>{title}</title>
{head}
</head>
<body>
<h1>{heading}</h1>
{body}
</body>
</html>
"""


def index_page(albums):
    body = "<p>Фотоархив пустой.</p>"
    if albums:
        links = [f'<li><a href="album{i}.html">{escape(name)}</a></li>'
                 for i, name in enumerate(albums, 1)]
        body = "<ul>\n" + "\n".join(links) + "\n</ul>"
    return page("Фотоархив", "Фотоархив", body)


def album_page(album, photos):
    title = f'Фотоальбом "{escape(album)}"'
    if not photos:
        return page(title, title, "<p>Фотоальбом пустой.</p>\n" + BACK)
    images = []
    for name in photos:
        url = quote(prefix(album) + name, safe="/")
        images.append(f'<img src="{url}" data-title="{escape(name)}">')
    body = "\n".join(['<div class="galleria">', *images, "</div>", BACK, RUN])
    return page(title, title, body, LIBRARIES)


def configure(s3, bucket):
    try:
        policy = json.loads(s3.get_bucket_policy(Bucket=bucket)["Policy"])
    except ClientError as error:
        if error.response["Error"]["Code"] != "NoSuchBucketPolicy":
            raise
        policy = {"Version": "2012-10-17", "Statement": []}
    statements = policy["Statement"]
    if isinstance(statements, dict):
        statements = [statements]
    sid = "CloudphotoPublicRead"
    policy["Statement"] = [s for s in statements if s.get("Sid") != sid]
    policy["Statement"].append({
        "Sid": sid, "Effect": "Allow", "Principal": "*",
        "Action": "s3:GetObject", "Resource": f"arn:aws:s3:::{bucket}/*",
    })
    s3.put_bucket_policy(Bucket=bucket, Policy=json.dumps(policy))
    s3.put_bucket_website(Bucket=bucket, WebsiteConfiguration={
        "IndexDocument": {"Suffix": "index.html"},
        "ErrorDocument": {"Key": "error.html"},
    })


def publish(archive):
    def save(key, html):
        archive.s3.put_object(Bucket=archive.bucket, Key=key, Body=html.encode(),
                              ContentType="text/html; charset=utf-8", CacheControl="no-cache")

    configure(archive.s3, archive.bucket)
    albums = archive.albums()
    for number, name in enumerate(albums, 1):
        save(f"album{number}.html", album_page(name, archive.photos(name)))
    save("error.html", page("Фотоархив", "Ошибка",
         '<p>Ошибка при доступе к фотоархиву. Вернитесь на '
         '<a href="index.html">главную страницу</a> фотоархива.</p>'))
    save("index.html", index_page(albums))
    # После удаления альбомов убираем только лишние пронумерованные страницы.
    for key in archive.keys("album"):
        match = re.fullmatch(r"album([1-9][0-9]*)\.html", key)
        if match and int(match[1]) > len(albums):
            archive.s3.delete_object(Bucket=archive.bucket, Key=key)
