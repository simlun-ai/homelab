variable "kubeconfig_path" {
  type     = string
  nullable = false
}

variable "state_key_command" {
  type     = list(string)
  nullable = false
}
