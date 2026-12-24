#!/usr/bin/env bash
# Give every Sysible repository a description, topics and a link back to the site.
#
# WHY. GitHub is a search engine for this audience, and four of these
# repositories had no description, no topics and no homepage link at all —
# Sysible-Server, Sysible-Workstation, SLOP and SLEP. Only one repo of the
# twelve had any topics. An org page of blank rows converts nobody, and a repo
# with no topics appears in none of the lists people browse.
#
# Descriptions are written for someone scanning GitHub search with a problem,
# not for someone who already knows the product name.
#
# Run it once, from anywhere, with a gh that can write repo settings:
#     bash tools/set_github_metadata.sh
# It is idempotent — running it again just sets the same values.
set -euo pipefail

org=sysiblesoftware

set_repo() {  # name, homepage, description
  echo "== $1"
  gh api -X PATCH "repos/$org/$1" \
    -f homepage="$2" -f description="$3" --silent
}
set_topics() {  # name, topics...
  local name=$1; shift
  local json; json=$(printf '%s\n' "$@" | jq -R . | jq -cs '{names: .}')
  gh api -X PUT "repos/$org/$name/topics" --input - <<<"$json" --silent
}

set_repo Sysible-Server "https://sysible.com/server" \
  "Headless Debian-stable server image with the container, Kubernetes and infrastructure-as-code toolchain already installed and verified — a new box ready to run your software, not ready to be configured. amd64 + arm64 ISOs."
set_topics Sysible-Server debian linux server iso live-build devops kubernetes docker infrastructure-as-code self-hosted

set_repo Sysible-Workstation "https://sysible.com/linux" \
  "Debian-stable GNOME workstation that arrives with Docker, Kubernetes, Terraform, Ansible and the AWS, Azure and Google CLIs installed and verified — about a day less setup than building the same machine by hand."
set_topics Sysible-Workstation debian linux workstation desktop gnome devops iso terraform ansible kubernetes developer-tools

set_repo Sysible-Linux-Operations-Platform "https://sysible.com/slop" \
  "One URL, one TLS certificate and one sign-in in front of the whole Sysible suite — Controller, the engineering platform, backups, baselines and the activity log — with shared accounts, groups, roles and one update channel."
set_topics Sysible-Linux-Operations-Platform linux self-hosted sso single-sign-on reverse-proxy operations sysadmin fleet-management platform

set_repo Sysible-Linux-Engineering-Platform "https://sysible.com/slep" \
  "Self-hosted console for authoring, orchestrating and running Ansible and Terraform, with a real in-browser IDE, a secrets vault, saved pipelines and a live run graph. Keep the playbooks and state you already have."
set_topics Sysible-Linux-Engineering-Platform ansible terraform automation self-hosted iac awx-alternative orchestration devops linux ide

set_repo SysTerm "https://sysible.com/systerm" \
  "Native GTK/VTE Linux terminal for people working across many machines at once: tabs, tiling split panes, and broadcast typing that sends every keystroke to every pane."
set_topics SysTerm terminal terminal-emulator gtk vte linux tiling broadcast sysadmin

set_repo Sysible-Connect "https://sysible.com/" \
  "Browser-based terminals for Linux hosts and VMs — reach a shell from the console with no inbound SSH and no client to install."
set_topics Sysible-Connect ssh terminal web-terminal linux self-hosted remote-access

# Controller already has a good description and seven topics; it was missing
# only the link back to the site, which is the one that sends GitHub traffic
# to a page that can convert it.
gh api -X PATCH "repos/$org/Sysible-Controller" -f homepage="https://sysible.com/controller" --silent
gh api -X PATCH "repos/$org/sysible-website"   -f homepage="https://sysible.com/" --silent

echo
echo "Done. Check the org page — every repo should now have a sentence, topics and a link."
