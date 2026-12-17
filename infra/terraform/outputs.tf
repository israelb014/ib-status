output "app_namespace" {
  description = "Namespace running IB Status."
  value       = kubernetes_namespace_v1.app.metadata[0].name
}

output "dashboard_url" {
  description = "Dashboard URL through the ingress."
  value       = "http://${var.ingress_host}/"
}

output "ib_status_revision" {
  description = "Deployed Helm revision of the ib-status release."
  value       = helm_release.ib_status.metadata.revision
}
