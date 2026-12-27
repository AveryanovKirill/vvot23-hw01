variable "folder_id" {
  type        = string
  description = "Каталог Yandex Cloud"
}

variable "bucket_name" {
  type        = string
  description = "Имя отдельного бакета совпадает с адресом сайта и с BUCKET"
}

variable "domain" {
  type        = string
  description = "Домен существующей публичной зоны, например vvot01.itiscl.ru"
}

variable "cert_id" {
  type        = string
  description = "Идентификатор выпущенного сертификата Certificate Manager"
}

variable "dns_zone_id" {
  type        = string
  description = "Полное имя сайта по условию ДЗ или идентификатор зоны Cloud DNS"
}

variable "zone_id" {
  type        = string
  default     = null
  description = "ID существующей зоны, если dns_zone_id содержит адрес сайта и имя ресурса отличается от ru-itiscl-vvotNN"
}

variable "force_destroy" {
  type        = bool
  default     = false
  description = "Разрешить при destroy удалить содержимое выделенного тестового бакета"
}
