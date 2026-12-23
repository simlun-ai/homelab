# WaitForFirstConsumer binds these claims only after Helm creates the pod.
resource "kubernetes_persistent_volume_claim_v1" "garage_meta" {
  metadata {
    name      = "garage-meta"
    namespace = kubernetes_namespace_v1.workload["garage"].metadata[0].name
  }

  spec {
    access_modes       = ["ReadWriteOnce"]
    storage_class_name = "backup-zfs-retain"
    resources {
      requests = { storage = "64Gi" }
    }
  }

  wait_until_bound = false
  lifecycle {
    prevent_destroy = true
  }
}

resource "kubernetes_persistent_volume_claim_v1" "garage_data" {
  metadata {
    name      = "garage-data"
    namespace = kubernetes_namespace_v1.workload["garage"].metadata[0].name
  }

  spec {
    access_modes       = ["ReadWriteOnce"]
    storage_class_name = "backup-zfs-retain"
    resources {
      requests = { storage = "5Ti" }
    }
  }

  wait_until_bound = false
  lifecycle {
    prevent_destroy = true
  }
}

resource "helm_release" "garage" {
  name      = "garage"
  namespace = kubernetes_namespace_v1.workload["garage"].metadata[0].name
  chart     = "./garage"
  # Disable automatic rollback before an incompatible on-disk migration.
  atomic = true
  wait   = true
  values = [yamlencode({
    metaClaim = kubernetes_persistent_volume_claim_v1.garage_meta.metadata[0].name
    dataClaim = kubernetes_persistent_volume_claim_v1.garage_data.metadata[0].name
    chartDigest = sha256(join("", [
      for name in sort(tolist(fileset("${path.module}/garage", "**"))) :
      filesha256("${path.module}/garage/${name}")
    ]))
  })]

  depends_on = [helm_release.openbao_readers]
}
