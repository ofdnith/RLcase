# Infraestrutura do deploy enxuto: uma EC2 com IP fixo, sem SSH, administrada pelo SSM.
# Roda pelo workflow .github/workflows/deploy.yml (OIDC, sem chave de acesso guardada).
# O estado fica no bucket rlcase-tfstate-<conta>, criado pelo deploy/aws/bootstrap.yml.

terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
  backend "s3" {} # bucket, key e região passados no terraform init pelo workflow
}

provider "aws" {
  region = var.regiao
  default_tags {
    tags = {
      Projeto       = "case-produtividade"
      GerenciadoPor = "terraform"
    }
  }
}

data "aws_vpc" "padrao" {
  default = true
}

# Ubuntu 24.04 oficial da Canonical (já vem com o agente do SSM).
data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"]
  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
}

# Só 80 e 443 abertos. Não há porta 22: a administração é pelo SSM.
resource "aws_security_group" "app" {
  name        = "rlcase-app"
  description = "App do case: HTTP (redireciona) e HTTPS"
  vpc_id      = data.aws_vpc.padrao.id

  ingress {
    description      = "HTTP, usado pelo Let's Encrypt e redirecionado para HTTPS"
    from_port        = 80
    to_port          = 80
    protocol         = "tcp"
    cidr_blocks      = ["0.0.0.0/0"]
    ipv6_cidr_blocks = ["::/0"]
  }

  ingress {
    description      = "HTTPS"
    from_port        = 443
    to_port          = 443
    protocol         = "tcp"
    cidr_blocks      = ["0.0.0.0/0"]
    ipv6_cidr_blocks = ["::/0"]
  }

  egress {
    from_port        = 0
    to_port          = 0
    protocol         = "-1"
    cidr_blocks      = ["0.0.0.0/0"]
    ipv6_cidr_blocks = ["::/0"]
  }
}

# Papel da máquina: falar com o SSM e só ler o bucket de deploy.
data "aws_iam_policy_document" "assume_ec2" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "app" {
  name               = "rlcase-ec2"
  assume_role_policy = data.aws_iam_policy_document.assume_ec2.json
}

resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.app.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

data "aws_iam_policy_document" "ler_bucket" {
  statement {
    actions   = ["s3:ListBucket"]
    resources = ["arn:aws:s3:::${var.bucket_deploy}"]
  }
  statement {
    actions   = ["s3:GetObject"]
    resources = ["arn:aws:s3:::${var.bucket_deploy}/*"]
  }
}

resource "aws_iam_role_policy" "ler_bucket" {
  name   = "ler-bucket-deploy"
  role   = aws_iam_role.app.id
  policy = data.aws_iam_policy_document.ler_bucket.json
}

resource "aws_iam_instance_profile" "app" {
  name = "rlcase-ec2"
  role = aws_iam_role.app.name
}

resource "aws_instance" "app" {
  ami                    = data.aws_ami.ubuntu.id
  instance_type          = var.tipo_instancia
  vpc_security_group_ids = [aws_security_group.app.id]
  iam_instance_profile   = aws_iam_instance_profile.app.name

  # "standard": a t3 nunca cobra crédito de CPU extra (o padrão "unlimited" pode cobrar).
  credit_specification {
    cpu_credits = "standard"
  }

  metadata_options {
    http_tokens = "required" # IMDSv2
  }

  root_block_device {
    volume_size = 20
    volume_type = "gp3"
    encrypted   = true
  }

  tags = {
    Name = "rlcase-app"
  }

  # Uma AMI nova não deve recriar a máquina sozinha num deploy.
  lifecycle {
    ignore_changes = [ami]
  }
}

resource "aws_eip" "app" {
  instance = aws_instance.app.id
  domain   = "vpc"

  tags = {
    Name = "rlcase-app"
  }
}
