import re
from html import escape
from urllib.parse import quote

from .archive import ArchiveError, prefix

ALL_USERS = "http://acs.amazonaws.com/groups/global/AllUsers"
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


def enable_public_read(s3, bucket):
    """Добавить группе AllUsers только READ, сохранив существующие разрешения."""
    acl = s3.get_bucket_acl(Bucket=bucket)
    grants = acl.get("Grants", [])
    public = [g["Permission"] for g in grants if g["Grantee"].get("URI") == ALL_USERS]
    if any(permission != "READ" for permission in public):
        raise ArchiveError("Проверьте избыточные публичные права бакета")
    if public:
        return
    if not grants:
        s3.put_bucket_acl(Bucket=bucket, ACL="public-read")
        return
    policy = {"Grants": grants + [
        {"Grantee": {"Type": "Group", "URI": ALL_USERS}, "Permission": "READ"}
    ]}
    if acl.get("Owner"):
        policy["Owner"] = acl["Owner"]
    s3.put_bucket_acl(Bucket=bucket, AccessControlPolicy=policy)


def publish(archive):
    def save(key, html):
        archive.s3.put_object(Bucket=archive.bucket, Key=key, Body=html.encode(),
                              ContentType="text/html; charset=utf-8", CacheControl="no-cache")

    archive.s3.put_bucket_website(Bucket=archive.bucket, WebsiteConfiguration={
        "IndexDocument": {"Suffix": "index.html"},
        "ErrorDocument": {"Key": "error.html"},
    })
    albums = archive.albums()
    for number, name in enumerate(albums, 1):
        photos = archive.photos(name)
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
    enable_public_read(archive.s3, archive.bucket)
