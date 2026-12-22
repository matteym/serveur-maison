#!/bin/bash
# installer.sh: from Ubuntu servers already on the same Tailscale to a cluster with its applications and its rules.
#
#   ./installer.sh                      looks at the machines, asks, shows the plan, does it after your yes
#   ./installer.sh --plan               the same questions, then only the plan
#   ./installer.sh --reponses F --oui   no question (answers from an earlier run; never contains a secret)
#   ./installer.sh --servir             publishes on Tailscale the applications merged since (existing cluster)
#
# Run it on the machine that will lead the cluster, from a clone of this repository. The other machines answer over SSH, as
# root or as a user whose sudo asks nothing. All the logic is in installer.py; this only checks what it needs.
set -euo pipefail
here=$(dirname "$(readlink -f "$0")")
stop() { echo "✗ $1" >&2; exit 1; }

. /etc/os-release
[ "${ID:-}" = ubuntu ] || stop "Il faut Ubuntu (ici : ${PRETTY_NAME:-inconnu})."
command -v tailscale >/dev/null || stop "Tailscale n'est pas installé : https://tailscale.com/download/linux, puis « sudo tailscale up »."
command -v ssh >/dev/null || stop "Il manque ssh : sudo apt install openssh-client"
python3 -c 'import yaml' 2>/dev/null || stop "Il manque python3-yaml : sudo apt install python3-yaml"
exec python3 -I "$here/installer.py" "$@"
