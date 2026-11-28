locals {
  kubelet_csr_approver = jsondecode(file("${path.module}/kubelet-csr-approver.json"))
  metrics_server       = jsondecode(file("${path.module}/metrics-server.json"))
}

resource "helm_release" "kubelet_csr_approver" {
  name      = "kubelet-csr-approver"
  namespace = "kube-system"
  chart     = "./kubelet-csr-approver-${local.kubelet_csr_approver.version}.tgz"
  values = [
    file("${path.module}/kubelet-csr-approver-values.yaml"),
    yamlencode({ image = { tag = "v${local.kubelet_csr_approver.app_version}@${local.kubelet_csr_approver.image_digest}" } }),
  ]
}

resource "helm_release" "metrics_server" {
  name      = "metrics-server"
  namespace = "kube-system"
  chart     = "./metrics-server-${local.metrics_server.version}.tgz"
  values = [
    file("${path.module}/metrics-server-values.yaml"),
    yamlencode({ image = { tag = "v${local.metrics_server.app_version}@${local.metrics_server.image_digest}" } }),
  ]

  depends_on = [helm_release.kubelet_csr_approver]
}
