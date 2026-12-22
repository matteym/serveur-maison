#!/bin/bash
# sauvegarde.sh: the nightly backup of a new cluster on a single machine (installer.sh). As root.
#
#   ./sauvegarde.sh preparer DOSSIER   once: the encrypted store on another disk, its password, every night at 3:30
#   ./sauvegarde.sh faire              now: the applications stop one or two minutes, so that their databases are whole
#   ./sauvegarde.sh essai              reads the last backup back beside the live data, checks every file, removes it
#   ./sauvegarde.sh rendre             puts the last backup back; what was there is kept, under .avant-DATE
#
# It covers the machine that leads the cluster: its database with the passwords, the data of its applications, your answers.
set -euo pipefail
CONF=/etc/theseus-sauvegarde
K3S=/var/lib/rancher/k3s
stop() { echo "✗ $1" >&2; exit 1; }
[ "$(id -u)" = 0 ] || stop "Lance-le avec sudo."
[ "${1:-}" = preparer ] || [ -f $CONF/dossier ] || stop "D'abord : sudo $0 preparer DOSSIER"
depot() { restic -r "$(cat $CONF/dossier)" --password-file $CONF/mot-de-passe "$@"; }
present() { depot cat config >/dev/null 2>&1 || stop "Sauvegarde introuvable dans $(cat $CONF/dossier) : le disque est-il branché ?"; }
arreter() { trap 'systemctl start k3s' EXIT; systemctl stop k3s; /usr/local/bin/k3s-killall.sh >/dev/null 2>&1 || true; }

case "${1:-}" in
preparer)
  dossier=${2:-}; [ -d "$dossier" ] || stop "Ce dossier n'existe pas : ${dossier:-(aucun)}"
  dossier=$(readlink -f "$dossier")
  [ "$(stat -c %d "$dossier")" != "$(stat -c %d $K3S)" ] || stop "$dossier est sur le même disque que les données : une panne emporterait les deux."
  command -v restic >/dev/null || { apt-get update -qq && apt-get install -y -qq restic >/dev/null; }
  install -d -m 700 $CONF
  [ -s $CONF/mot-de-passe ] || (umask 077; head -c 24 /dev/urandom | base64 > $CONF/mot-de-passe)
  echo "$dossier/theseus" > $CONF/dossier
  depot cat config >/dev/null 2>&1 || depot init >/dev/null
  install -m 755 "$(readlink -f "$0")" /usr/local/sbin/theseus-sauvegarde
  printf '[Unit]\nDescription=Sauvegarde du serveur\n[Service]\nType=oneshot\nExecStart=/usr/local/sbin/theseus-sauvegarde faire\n' > /etc/systemd/system/theseus-sauvegarde.service
  printf '[Timer]\nOnCalendar=*-*-* 03:30\nPersistent=true\n[Install]\nWantedBy=timers.target\n' > /etc/systemd/system/theseus-sauvegarde.timer
  systemctl daemon-reload; systemctl enable --now theseus-sauvegarde.timer 2>/dev/null
  echo "✓ Prêt. Recopie le mot de passe hors de cette machine, sans lui la sauvegarde est illisible : sudo cat $CONF/mot-de-passe" ;;
faire)
  present; arreter
  depot backup --quiet $K3S/server $K3S/storage /etc/rancher $(ls -d /root/.config/theseus /home/*/.config/theseus 2>/dev/null)
  systemctl start k3s; trap - EXIT
  depot forget --quiet --keep-daily 7 --keep-weekly 5 --keep-monthly 6 --prune
  echo "✓ Sauvegarde faite, les applications redémarrent" ;;
essai)
  present; t=$(mktemp -d -p "$K3S"); trap 'rm -rf "$t"' EXIT
  depot restore latest --quiet --target "$t" --verify
  echo "✓ $(find "$t" -type f | wc -l) fichiers relus et vérifiés" ;;
rendre)
  present; arreter; d=$(date +%Y%m%d-%H%M%S)
  for x in $K3S/server $K3S/storage; do [ ! -e "$x" ] || mv "$x" "$x.avant-$d"; done
  depot restore latest --quiet --target / --include $K3S --verify
  echo "✓ Sauvegarde remise. L'état d'avant est dans $K3S/*.avant-$d : efface-le quand tout va bien" ;;
*) sed -n 2,11p "$0"; exit 1 ;;
esac
