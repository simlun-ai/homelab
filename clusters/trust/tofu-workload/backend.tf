terraform {
  backend "local" {}

  encryption {
    key_provider "external" "trust" {
      command = var.state_key_command
    }

    method "aes_gcm" "trust" {
      keys = key_provider.external.trust
    }

    state {
      method   = method.aes_gcm.trust
      enforced = true
    }

    plan {
      method   = method.aes_gcm.trust
      enforced = true
    }
  }
}
