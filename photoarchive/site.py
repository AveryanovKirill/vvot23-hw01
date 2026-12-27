import re
from html import escape
from urllib.parse import quote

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


def publish(archive):
    def save(key, html):
        archive.s3.put_object(Bucket=archive.bucket, Key=key, Body=html.encode(),
                              ACL="public-read",
                              ContentType="text/html; charset=utf-8", CacheControl="no-cache")

    archive.s3.put_bucket_website(Bucket=archive.bucket, WebsiteConfiguration={
        "IndexDocument": {"Suffix": "index.html"},
        "ErrorDocument": {"Key": "error.html"},
    })
    albums = archive.albums()
    for number, name in enumerate(albums, 1):
        photos = archive.photos(name)
        # Публикуем только фотографии и HTML. Права самого бакета остаются прежними.
        for photo in photos:
            archive.s3.put_object_acl(Bucket=archive.bucket, Key=prefix(name) + photo,
                                      ACL="public-read")
        save(f"album{number}.html", album_page(name, photos))
    save("error.html", page("Фотоархив", "Ошибка",
         '<p>Ошибка при доступе к фотоархиву. Вернитесь на '
         '<a href="index.html">главную страницу</a> фотоархива.</p>'))
    save("index.html", index_page(albums))
    # После удаления альбомов убираем только лишние пронумерованные страницы.
    for key in archive.keys("album"):
        match = re.fullmatch(r"album([1-9][0-9]*)\.html", key)
        if match and int(match[1]) > len(albums):
            archive.s3.delete_object(Bucket=archive.bucket, Key=key)
