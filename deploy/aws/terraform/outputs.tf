output "instance_id" {
  value = aws_instance.app.id
}

output "ip_publico" {
  value = aws_eip.app.public_ip
}
