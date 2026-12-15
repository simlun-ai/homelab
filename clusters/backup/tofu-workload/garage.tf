resource "helm_release" "garage" {
  name      = "garage"
  namespace = kubernetes_namespace_v1.workload["garage"].metadata[0].name
  chart     = "./garage"
  atomic    = true
  values = [yamlencode({
    chartDigest = sha256(join("", [
      for name in sort(tolist(fileset("${path.module}/garage", "**"))) :
      filesha256("${path.module}/garage/${name}")
    ]))
  })]

  depends_on = [helm_release.openbao_readers]
}
