# Keep workload lifetimes independent of OpenBao reader grants.
resource "kubernetes_namespace_v1" "workload" {
  for_each = toset(["garage"])

  metadata {
    name = each.key
  }
}
