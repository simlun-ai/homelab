locals {
  certificate_publishers = {
    cert-backup-garage = {
      hostname  = "s3.k8s-aux.simlun.se"
      remoteKey = "backup/garage/tls"
    }
  }
  certificate_factory_digest = sha256(join("", [
    for name in sort(tolist(fileset("${path.module}/certificate-factory", "**"))) :
    filesha256("${path.module}/certificate-factory/${name}")
  ]))
}

resource "kubernetes_namespace_v1" "certificate_publisher" {
  for_each = local.certificate_publishers
  metadata {
    name = each.key
  }
}

resource "helm_release" "certificate_publisher" {
  for_each  = local.certificate_publishers
  name      = each.key
  namespace = kubernetes_namespace_v1.certificate_publisher[each.key].metadata[0].name
  chart     = "./certificate-factory"
  atomic    = true
  values = [yamlencode(merge(each.value, {
    chartDigest = local.certificate_factory_digest
  }))]

  depends_on = [helm_release.external_secrets]
}
