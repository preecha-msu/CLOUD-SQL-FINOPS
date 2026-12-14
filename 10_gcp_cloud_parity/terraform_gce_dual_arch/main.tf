terraform {
  required_version = ">= 1.5.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.40"
    }
  }
}

variable "project_id" {
  type = string
}
variable "region" {
  type = string
  default = "asia-southeast1"
}
variable "zone" {
  type = string
  default = "asia-southeast1-b"
}

provider "google" {
  project = var.project_id
  region  = var.region
  zone    = var.zone
}

locals {
  arch_matrix = {
    intel_n2 = { machine_type = "n2-standard-8",  arch_label = "gce_n2_intel_cascade" }
    amd_n2d  = { machine_type = "n2d-standard-8", arch_label = "gce_n2d_amd_epyc" }
  }
}

resource "google_compute_disk" "finops_pd_ssd" {
  for_each = local.arch_matrix
  name     = "finops-pdssd-${each.key}"
  type     = "pd-ssd"
  zone     = var.zone
  size     = 500
  labels = {
    finops_exp  = "plsql_finops_v2_oss5"
    finops_arch = each.value.arch_label
  }
}

resource "google_compute_instance" "finops_bench_vm" {
  for_each     = local.arch_matrix
  name         = "finops-vm-${each.key}"
  machine_type = each.value.machine_type
  zone         = var.zone

  boot_disk {
    initialize_params {
      image = "ubuntu-os-cloud/ubuntu-2404-lts-amd64"
      size  = 50
      type  = "pd-standard"
    }
  }

  attached_disk {
    source      = google_compute_disk.finops_pd_ssd[each.key].id
    device_name = "finops-ssd"
  }

  network_interface {
    network = "default"
    access_config {}
  }

  labels = {
    finops_exp  = "plsql_finops_v2_oss5"
    finops_arch = each.value.arch_label
  }
}
