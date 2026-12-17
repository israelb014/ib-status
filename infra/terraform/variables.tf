variable "kubeconfig_path" {
  description = "Path to the kubeconfig file."
  type        = string
  default     = "~/.kube/config"
}

variable "kube_context" {
  description = "kubeconfig context to deploy into (kind names it kind-<cluster>)."
  type        = string
  default     = "kind-ib-status"
}

variable "image_registry" {
  description = "Registry/owner prefix for the ib-status-<service> images."
  type        = string
  default     = "ghcr.io/israelb014"
}

variable "image_tag" {
  description = "Image tag for api, worker and web (the git SHA in CI)."
  type        = string

  validation {
    condition     = can(regex("^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$", var.image_tag))
    error_message = "image_tag must be a valid OCI tag."
  }
}

variable "ingress_host" {
  description = "Host name routed to IB Status by the ingress."
  type        = string
  default     = "ib-status.localtest.me"
}

variable "app_values_file" {
  description = "Extra values file for the ib-status chart, relative to the chart directory."
  type        = string
  default     = "values-ci.yaml"
}

variable "ingress_nginx_chart_version" {
  description = "ingress-nginx Helm chart version."
  type        = string
  default     = "4.15.1"
}

variable "kube_prometheus_stack_chart_version" {
  description = "kube-prometheus-stack Helm chart version."
  type        = string
  default     = "96.5.0"
}
