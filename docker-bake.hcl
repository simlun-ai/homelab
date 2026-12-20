variable "CI_MOCK_SWAP" {
  default = "0"
}

group "default" {
  targets = ["lint", "typecheck", "ansible-lint", "helpers", "secrets-validate", "ups", "syntax", "trust-render", "backup-render", "trust-validate", "trust-native"]
}

group "ci" {
  targets = ["lint", "typecheck", "ansible-lint", "helpers", "secrets-validate", "ups", "syntax", "trust-render", "backup-render", "trust-validate", "trust-native"]
}

target "_common" {
  context = "."
  dockerfile = "ci/Dockerfile"
  platforms = ["linux/amd64"]
  output = ["type=cacheonly"]
}

target "helpers" {
  inherits = ["_common"]
  target = "helpers"
  args = { CI_MOCK_SWAP = CI_MOCK_SWAP }
  no-cache-filter = ["helpers"]
}

target "secrets-validate" {
  inherits = ["_common"]
  target = "secrets-validate"
  no-cache-filter = ["secrets-validate"]
}

target "ups" {
  inherits = ["_common"]
  target = "ups"
  no-cache-filter = ["ups"]
}

target "syntax" {
  inherits = ["_common"]
  target = "syntax"
  no-cache-filter = ["syntax"]
}

target "lint" {
  inherits = ["_common"]
  target = "lint"
  no-cache-filter = ["lint"]
}

target "lint-tool" {
  inherits = ["_common"]
  target = "lint-tools"
  tags = ["homelab-ruff:local"]
  output = ["type=docker"]
}

target "typecheck" {
  inherits = ["_common"]
  target = "typecheck"
  no-cache-filter = ["typecheck"]
}

target "ansible-lint" {
  inherits = ["_common"]
  target = "ansible-lint"
  no-cache-filter = ["ansible-lint"]
}

target "trust-render" {
  inherits = ["_common"]
  target = "trust-render"
  no-cache-filter = ["trust-render"]
}

target "backup-render" {
  inherits = ["_common"]
  target = "backup-render"
  no-cache-filter = ["backup-render"]
}

target "trust-validate" {
  inherits = ["_common"]
  target = "trust-validate"
  no-cache-filter = ["trust-validate"]
}

target "trust-native" {
  inherits = ["_common"]
  target = "trust-native"
  args = { CI_MOCK_SWAP = CI_MOCK_SWAP }
  no-cache-filter = ["trust-native"]
}
