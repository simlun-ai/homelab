locals {
  openbao_readers = jsondecode(file("${path.module}/openbao-readers.generated.json"))
  openbao_readers_digest = sha256(join("", [
    for name in sort(tolist(fileset("${path.module}/openbao-readers", "**"))) :
    filesha256("${path.module}/openbao-readers/${name}")
  ]))
}

resource "helm_release" "openbao_readers" {
  for_each  = local.openbao_readers
  name      = "openbao-readers"
  namespace = kubernetes_namespace_v1.workload[each.key].metadata[0].name
  chart     = "./openbao-readers"
  atomic    = true
  values = [yamlencode({
    chartDigest = local.openbao_readers_digest
    readers     = each.value
  })]
}
