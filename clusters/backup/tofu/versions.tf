terraform {
  required_version = "= 1.13.9"

  required_providers {
    helm = {
      source  = "hashicorp/helm"
      version = "= 3.3.0"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "= 3.5.0"
    }
  }

  backend "local" {}

  encryption {
    key_provider "external" "backup" {
      command = var.state_key_command
    }

    method "aes_gcm" "backup" {
      keys = key_provider.external.backup
    }

    state {
      method   = method.aes_gcm.backup
      enforced = true
    }

    plan {
      method   = method.aes_gcm.backup
      enforced = true
    }
  }
}

variable "state_key_command" {
  type     = list(string)
  nullable = false
}

variable "kubeconfig_path" {
  type     = string
  nullable = false
}

provider "helm" {
  kubernetes = {
    config_path = var.kubeconfig_path
  }
}

provider "kubernetes" {
  config_path = var.kubeconfig_path
}
