locals {
  cert_manager = jsondecode(file("${path.module}/cert-manager.json"))
}

resource "kubernetes_namespace_v1" "cert_manager" {
  metadata {
    name = "cert-manager"
  }
}

resource "helm_release" "cert_manager" {
  name          = "cert-manager"
  namespace     = kubernetes_namespace_v1.cert_manager.metadata[0].name
  chart         = "./cert-manager-${local.cert_manager.version}.tgz"
  values        = [file("${path.module}/cert-manager-values.yaml")]
  atomic        = true
  wait_for_jobs = true
  timeout       = 300
}
