locals {
  traefik = jsondecode(file("${path.module}/traefik.json"))
}

resource "kubernetes_namespace_v1" "traefik" {
  metadata {
    name = "traefik"
  }
}

resource "helm_release" "traefik" {
  name      = "traefik"
  namespace = kubernetes_namespace_v1.traefik.metadata[0].name
  chart     = "./traefik-${local.traefik.version}.tgz"
  values    = [file("${path.module}/traefik-values.yaml")]
  skip_crds = true
  atomic    = true
  timeout   = 300

  depends_on = [helm_release.backup_metallb_config]
}
