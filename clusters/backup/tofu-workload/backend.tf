terraform {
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
