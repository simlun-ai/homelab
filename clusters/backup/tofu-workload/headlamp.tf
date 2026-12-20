locals {
  headlamp = jsondecode(file("${path.module}/headlamp.json"))
}

resource "helm_release" "headlamp" {
  name      = "headlamp"
  namespace = kubernetes_namespace_v1.workload["headlamp"].metadata[0].name
  chart     = "./headlamp-${local.headlamp.version}.tgz"
  atomic    = true
  values = [
    file("${path.module}/headlamp-values.yaml"),
    yamlencode({
      config = { inClusterContextName = "backup" }
      image  = { tag = "v${local.headlamp.version}@${local.headlamp.image_digest}" }
    }),
  ]

  depends_on = [helm_release.openbao_readers["headlamp"]]
}
