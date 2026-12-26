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
    condition     = output.site == "https://photos.vvot01.itiscl.ru/" && yandex_dns_recordset.photos.name == "photos.vvot01.itiscl.ru."
    error_message = "Проверьте домен сайта и CNAME."
  }
  assert {
    condition     = contains(yandex_dns_recordset.photos.data, "photos.vvot01.itiscl.ru.website.yandexcloud.net.")
    error_message = "CNAME должен указывать на веб-сайт бакета."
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
