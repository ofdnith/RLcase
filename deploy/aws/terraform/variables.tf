variable "regiao" {
  description = "Região da AWS"
  type        = string
  default     = "us-east-2"
}

variable "tipo_instancia" {
  description = "Tipo da EC2 (t3.micro: ~US$ 7,60 por mês)"
  type        = string
  default     = "t3.micro"
}

variable "bucket_deploy" {
  description = "Bucket com o código empacotado e os dados do case (rlcase-deploy-<conta>)"
  type        = string
}
