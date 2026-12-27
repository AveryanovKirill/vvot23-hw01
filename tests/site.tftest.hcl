mock_provider "yandex" {
  mock_data "yandex_dns_zone" {
    defaults = {
      id     = "existing-zone"
      zone   = "vvot01.itiscl.ru."
      public = true
    }
  }
}

variables {
  folder_id   = "example-folder"
  cert_id     = "example-certificate"
  domain      = "vvot01.itiscl.ru"
  bucket_name = "photos.vvot01.itiscl.ru"
  dns_zone_id = "photos.vvot01.itiscl.ru"
}

run "website" {
  command = plan
  assert {
    condition     = data.yandex_dns_zone.existing.name == "ru-itiscl-vvot01"
    error_message = "Проверьте имя учебной зоны Cloud DNS."
  }
  assert {
    condition     = output.site == "https://photos.vvot01.itiscl.ru/" && yandex_dns_recordset.photos.name == "photos.vvot01.itiscl.ru."
    error_message = "Проверьте домен сайта и CNAME."
  }
  assert {
    condition     = contains(yandex_dns_recordset.photos.data, "photos.vvot01.itiscl.ru.website.yandexcloud.net.")
    error_message = "CNAME должен указывать на веб-сайт бакета."
  }
}

run "hosting_and_permissions" {
  command = plan
  variables {
    zone_id = "custom-zone"
  }
  assert {
    condition     = data.yandex_dns_zone.existing.dns_zone_id == "custom-zone"
    error_message = "Явно переданный ID должен иметь приоритет над именем зоны."
  }
  assert {
    condition     = yandex_storage_bucket.photos.website[0].index_document == "index.html" && yandex_storage_bucket.photos.website[0].error_document == "error.html"
    error_message = "Проверьте страницу сайта и страницу ошибки."
  }
  assert {
    condition     = one(yandex_storage_bucket.photos.https).certificate_id == var.cert_id && !yandex_storage_bucket.photos.force_destroy
    error_message = "Сертификат должен быть подключён, автоматическая очистка по умолчанию выключена."
  }
  assert {
    condition     = yandex_storage_bucket_iam_binding.cli.bucket == var.bucket_name && yandex_storage_bucket_iam_binding.cli.role == "storage.admin"
    error_message = "Роль сервисного аккаунта должна действовать только на учебный бакет."
  }
}

run "existing_zone_id" {
  command = plan
  variables {
    dns_zone_id = "existing-zone"
  }
  assert {
    condition     = data.yandex_dns_zone.existing.dns_zone_id == "existing-zone"
    error_message = "Ожидался идентификатор существующей зоны."
  }
}

run "wrong_bucket" {
  command = plan
  variables {
    bucket_name = "unrelated.example.org"
  }
  expect_failures = [yandex_storage_bucket.photos]
}
