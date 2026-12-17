locals {
  app_namespace        = "ib-status"
  monitoring_namespace = "monitoring"
  chart_path           = "${path.module}/../../deploy/helm/ib-status"
  db_secret_name       = "ib-status-db"
  common_labels = {
    "app.kubernetes.io/part-of"    = "ib-status"
    "app.kubernetes.io/managed-by" = "terraform"
  }
}

# ---------------------------------------------------------------- namespaces

resource "kubernetes_namespace_v1" "app" {
  metadata {
    name = local.app_namespace
    labels = merge(local.common_labels, {
      "pod-security.kubernetes.io/enforce" = "baseline"
      "pod-security.kubernetes.io/warn"    = "restricted"
    })
  }
}

resource "kubernetes_namespace_v1" "monitoring" {
  metadata {
    name   = local.monitoring_namespace
    labels = local.common_labels
  }
}

# ----------------------------------------------------------- database secret

# Generated at apply time and stored only in Terraform state and the cluster.
resource "random_password" "db_user" {
  length  = 32
  special = false
}

resource "random_password" "db_admin" {
  length  = 32
  special = false
}

resource "kubernetes_secret_v1" "db" {
  metadata {
    name      = local.db_secret_name
    namespace = kubernetes_namespace_v1.app.metadata[0].name
    labels    = local.common_labels
  }

  data = {
    "password"          = random_password.db_user.result
    "postgres-password" = random_password.db_admin.result
  }

  type = "Opaque"
}

# ------------------------------------------------------------ ingress-nginx

resource "helm_release" "ingress_nginx" {
  name             = "ingress-nginx"
  repository       = "https://kubernetes.github.io/ingress-nginx"
  chart            = "ingress-nginx"
  version          = var.ingress_nginx_chart_version
  namespace        = "ingress-nginx"
  create_namespace = true
  wait             = true
  timeout          = 600

  values = [file("${path.module}/values/ingress-nginx-kind.yaml")]
}

# --------------------------------------------------- kube-prometheus-stack

resource "helm_release" "kube_prometheus_stack" {
  name       = "kube-prometheus-stack"
  repository = "https://prometheus-community.github.io/helm-charts"
  chart      = "kube-prometheus-stack"
  version    = var.kube_prometheus_stack_chart_version
  namespace  = kubernetes_namespace_v1.monitoring.metadata[0].name
  wait       = true
  timeout    = 900

  values = [file("${path.module}/values/kube-prometheus-stack.yaml")]
}

# ---------------------------------------------------------------- ib-status

resource "helm_release" "ib_status" {
  name              = "ib-status"
  chart             = local.chart_path
  namespace         = kubernetes_namespace_v1.app.metadata[0].name
  dependency_update = true
  wait              = true
  wait_for_jobs     = true
  timeout           = 900

  values = [file("${local.chart_path}/${var.app_values_file}")]

  set = [
    { name = "image.registry", value = var.image_registry },
    { name = "image.tag", value = var.image_tag },
    { name = "ingress.host", value = var.ingress_host },
    { name = "database.existingSecret", value = kubernetes_secret_v1.db.metadata[0].name },
    { name = "database.createSecret", value = "false" },
    { name = "postgresql.auth.existingSecret", value = kubernetes_secret_v1.db.metadata[0].name },
    { name = "networkPolicy.monitoringNamespace", value = local.monitoring_namespace },
  ]

  # The ServiceMonitor CRD and the ingress admission webhook must exist first.
  depends_on = [
    helm_release.ingress_nginx,
    helm_release.kube_prometheus_stack,
  ]
}
