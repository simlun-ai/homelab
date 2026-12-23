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

# Hand the existing Secret to the Trust DNS token helper without deleting it.
removed {
  from = kubernetes_secret_v1.cert_manager_cloudflare

  lifecycle {
    destroy = false
  }
}

# The separate Helm release lets the webhook and CRDs become ready before
# Helm submits ClusterIssuers, including on an empty cluster.
resource "helm_release" "trust_acme_issuers" {
  name      = "trust-acme-issuers"
  namespace = kubernetes_namespace_v1.cert_manager.metadata[0].name
  chart     = "./trust-acme-issuers"
  values = [yamlencode({
    cloudflareTokenSecret = "trust-cert-manager-cloudflare"
  })]
  atomic  = true
  timeout = 300

  depends_on = [helm_release.cert_manager]
}
