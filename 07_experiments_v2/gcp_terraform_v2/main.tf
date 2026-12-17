terraform {
  required_version = ">= 1.5.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
  }
}

variable "project_id" { type = string }
variable "allowed_ssh_cidr" { type = string }
variable "payload_dir" { type = string }

provider "google" {
  project = var.project_id
  region  = "asia-southeast1"
  zone    = "asia-southeast1-b"
}

resource "google_storage_bucket" "finops_v2_lake" {
  name                        = "${var.project_id}-finops-v2-lake"
  location                    = "ASIA-SOUTHEAST1"
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  force_destroy               = true
}

resource "google_storage_bucket_object" "runner_py" {
  name   = "payload/gcp_v2_runner.py"
  bucket = google_storage_bucket.finops_v2_lake.name
  source = "${var.payload_dir}/gcp_v2_runner.py"
}

resource "google_storage_bucket_object" "bootstrap_sh" {
  name   = "payload/gcp_v2_bootstrap.sh"
  bucket = google_storage_bucket.finops_v2_lake.name
  source = "${var.payload_dir}/gcp_v2_bootstrap.sh"
}

resource "google_compute_firewall" "finops_v2_ssh" {
  name          = "finops-v2-allow-ssh-researcher"
  network       = "default"
  source_ranges = [var.allowed_ssh_cidr]
  target_tags   = ["finops-v2-bench"]
  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
}

resource "google_compute_instance" "finops_v2_vm" {
  name         = "finops-v2-n2-std-8"
  machine_type = "n2-standard-8"
  zone         = "asia-southeast1-b"
  tags         = ["finops-v2-bench"]
  depends_on   = [google_storage_bucket_object.runner_py, google_storage_bucket_object.bootstrap_sh]

  boot_disk {
    auto_delete = true
    initialize_params {
      image = "ubuntu-os-cloud/ubuntu-2404-lts-amd64"
      size  = 500
      type  = "pd-ssd"
    }
  }

  network_interface {
    network = "default"
    access_config {}
  }

  service_account {
    scopes = ["https://www.googleapis.com/auth/cloud-platform"]
  }

  metadata_startup_script = <<-EOT
    #!/bin/bash
    set -e
    BUCKET="${var.project_id}-finops-v2-lake"
    TOKEN=$(curl -s -H "Metadata-Flavor: Google" "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token" | sed -n 's/.*"access_token":"\([^"]*\)".*/\1/p')
    curl -fsSL -H "Authorization: Bearer $${TOKEN}" "https://storage.googleapis.com/storage/v1/b/$${BUCKET}/o/payload%2Fgcp_v2_runner.py?alt=media" -o /root/gcp_v2_runner.py
    curl -fsSL -H "Authorization: Bearer $${TOKEN}" "https://storage.googleapis.com/storage/v1/b/$${BUCKET}/o/payload%2Fgcp_v2_bootstrap.sh?alt=media" -o /root/gcp_v2_bootstrap.sh
    sed -i 's/\r$//' /root/gcp_v2_bootstrap.sh /root/gcp_v2_runner.py
    chmod +x /root/gcp_v2_bootstrap.sh
    bash /root/gcp_v2_bootstrap.sh
  EOT
}

output "vm_external_ip" {
  value = google_compute_instance.finops_v2_vm.network_interface[0].access_config[0].nat_ip
}