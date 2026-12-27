terraform {
  required_version = ">= 1.5.0"
  required_providers {
    yandex = {
      source  = "yandex-cloud/yandex"
      version = "0.250.0"
    }
  }
}

# Токен провайдер читает из YC_TOKEN.
provider "yandex" {
  folder_id = var.folder_id
}

locals {
  domain       = trimsuffix(var.domain, ".")
  dns_input    = trimsuffix(var.dns_zone_id, ".")
  is_fqdn      = strcontains(local.dns_input, ".")
  site         = local.is_fqdn ? local.dns_input : "photos.${local.domain}"
  zone_id      = local.is_fqdn ? var.zone_id : local.dns_input
  account_name = "cloudphoto-${substr(sha256(var.bucket_name), 0, 10)}"
}

data "yandex_dns_zone" "existing" {
  folder_id   = var.folder_id
  dns_zone_id = local.zone_id
  # Без явного ID ищем зону по схеме vvot01.itiscl.ru → ru-itiscl-vvot01.
  name = local.zone_id == null ? join("-", reverse(split(".", local.domain))) : null

  lifecycle {
    postcondition {
      condition     = self.public && trimsuffix(self.zone, ".") == local.domain
      error_message = "Выбранная публичная зона должна совпадать с domain."
    }
  }
}

resource "yandex_storage_bucket" "photos" {
  folder_id     = var.folder_id
  bucket        = var.bucket_name
  force_destroy = var.force_destroy

  website {
    index_document = "index.html"
    error_document = "error.html"
  }

  https {
    certificate_id = var.cert_id
  }

  lifecycle {
    precondition {
      condition     = var.bucket_name == local.site && local.site == "photos.${local.domain}"
      error_message = "Имя бакета и адрес сайта должны совпадать с photos.<domain>."
    }
  }
}

resource "yandex_dns_recordset" "photos" {
  zone_id = data.yandex_dns_zone.existing.id
  name    = "${local.site}."
  type    = "CNAME"
  ttl     = 300
  data    = ["${yandex_storage_bucket.photos.bucket}.website.yandexcloud.net."]
}

resource "yandex_iam_service_account" "cli" {
  folder_id = var.folder_id
  name      = local.account_name
}

resource "yandex_storage_bucket_iam_binding" "cli" {
  bucket  = yandex_storage_bucket.photos.bucket
  role    = "storage.admin"
  members = ["serviceAccount:${yandex_iam_service_account.cli.id}"]
}

resource "yandex_iam_service_account_static_access_key" "cli" {
  service_account_id = yandex_iam_service_account.cli.id
  description        = "cloudphoto"
  depends_on         = [yandex_storage_bucket_iam_binding.cli]
}
