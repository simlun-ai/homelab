locals {
  metrics_server = jsondecode(file("${path.module}/metrics-server.json"))
}

resource "helm_release" "metrics_server" {
  name      = "metrics-server"
  namespace = "kube-system"
  chart     = "./metrics-server-${local.metrics_server.version}.tgz"
  atomic    = true
  values = [
    file("${path.module}/metrics-server-values.yaml"),
    yamlencode({ image = { tag = "v${local.metrics_server.app_version}@${local.metrics_server.image_digest}" } }),
  ]

  depends_on = [helm_release.cert_manager]
}
