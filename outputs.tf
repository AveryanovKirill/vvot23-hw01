output "site" {
  value = "https://${local.site}/"
}

output "bucket" {
  value = yandex_storage_bucket.photos.bucket
}

output "access_key" {
  value     = yandex_iam_service_account_static_access_key.cli.access_key
  sensitive = true
}

output "secret_key" {
  value     = yandex_iam_service_account_static_access_key.cli.secret_key
  sensitive = true
}
