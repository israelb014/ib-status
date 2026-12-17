terraform {
  required_version = ">= 1.9.0"

  required_providers {
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 3.6"
    }
    helm = {
      source  = "hashicorp/helm"
      version = "~> 3.3"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.9"
    }
  }

  # Local state is fine for this demo (the kind cluster is ephemeral).
  # In production, state would live in a remote backend with locking, e.g.:
  #
  # backend "s3" {
  #   bucket       = "ib-status-terraform-state"
  #   key          = "ib-status/terraform.tfstate"
  #   region       = "eu-central-1"
  #   encrypt      = true
  #   use_lockfile = true
  # }
}
