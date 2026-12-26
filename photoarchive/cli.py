import os
import sys

import boto3
from boto3.exceptions import Boto3Error
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from .archive import Archive, ArchiveError

OPTIONS = {
    "list": {"--album"},
    "upload": {"--album", "--path"},
    "download": {"--album", "--path"},
    "delete": {"--album", "--photo"},
    "mksite": set(),
}


def parse(args):
    invalid = ArchiveError("Ошибка в аргументах")
    if not args or args[0] not in OPTIONS or len(args) % 2 == 0:
        raise invalid
    command = args[0]
    options = {}
    for key, value in zip(args[1::2], args[2::2]):
        if key not in OPTIONS[command] or key in options or not value or value.startswith("--"):
            raise invalid
        if key != "--path" and "/" in value:
            raise invalid
        options[key] = value
    if command in ("upload", "download", "delete") and "--album" not in options:
        raise invalid
    return command, options


def connect():
    return boto3.client(
        "s3", endpoint_url="https://storage.yandexcloud.net", region_name="ru-central1",
        aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["AWS_SECRET_ACCESS_KEY"],
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"},
                      request_checksum_calculation="when_required",
                      response_checksum_validation="when_required"),
    )


def main(args=None):
    try:
        if not all(os.getenv(k) for k in ("BUCKET", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")):
            raise ArchiveError("Не заданы переменные окружения")
        command, opts = parse(sys.argv[1:] if args is None else args)
        archive = Archive(connect(), os.environ["BUCKET"])
        album = opts.get("--album")
        path = opts.get("--path", ".")
        if command == "list":
            for name in archive.albums() if album is None else archive.photos(album):
                print(name)
        elif command == "upload":
            archive.upload(album, path)
        elif command == "download":
            archive.download(album, path)
        elif command == "delete":
            archive.delete(album, opts.get("--photo"))
        else:
            from .site import publish
            publish(archive)
        return 0
    except (ArchiveError, OSError, ValueError) as error:
        print(error, file=sys.stderr)
    except ClientError as error:
        print("Ошибка Object Storage", error.operation_name,
              error.response["Error"]["Code"], file=sys.stderr)
    except (Boto3Error, BotoCoreError) as error:
        print("Ошибка передачи данных", type(error).__name__, file=sys.stderr)
    return 1
