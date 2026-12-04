# Example Proxmox Host Facts (Template)

Copy this file to your own private repository or local path, replace the sample
values below with verified output from `hostnamectl`, `pveversion -v`,
`pvesm status`, and `lsblk -f`, and pass it via `HOST_FACTS_FILE=...`.

## Host

- Hostname: `pve-node-01`
- Management IP: `192.0.2.10` (RFC 5737 documentation placeholder)
- OS: Debian 12 / 13
- Proxmox VE: 8.x / 9.x

## Cluster Role

- Cluster: `homelab-cluster` (standalone or clustered — verify with `sudo -n pvecm status`)
- Intended role: general-purpose LXCs and IaC operations
- Management LXC: `700` (`iac-mgmt.example.internal`)

## Storage

- System disk: NVMe SSD (`local`, `local-lvm`)
- Backup storage: `pbs-backup` (verify reachability with `sudo -n pvesm status`)

## Agent Environment

- Dedicated operator: `agentops`
- Work directory: `/home/agentops/work`
- Sudo policy: `readonly` (explicitly upgrade or run mutating commands manually as root)
