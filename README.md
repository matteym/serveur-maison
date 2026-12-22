# Ton serveur à la maison : guide d'installation

Ce guide transforme un PC Ubuntu en serveur privé : photos, fichiers, mots de passe, papiers, films, factures. Tu le suis dans l'ordre, une étape à la fois. Après chaque étape, il dit ce que tu dois voir, et quoi faire sinon.

Tu utilises **tes propres comptes et mots de passe**. Rien de ce guide ne contient ceux de quelqu'un d'autre.

**Ce qui a été essayé** porte la marque ✅. Le reste porte la marque ⚠️ *non testé* : lis bien le résultat avant de continuer.

> L'essai du 22/12/2026 : Ubuntu 24.04 vierge, dans une machine virtuelle de 3 Go, avec Memos et un disque de sauvegarde virtuel. Tout a été joué : plan, installation, sauvegarde, fichier abîmé puis restauré, désinstallation. Paperless-ngx a été essayé à part. **Tailscale y était simulé**, et les autres applications n'ont pas été lancées.

## 1. Ce que tu vas obtenir

- Des applications choisies dans une liste, chacune avec son adresse `https://`.
- **Privées** : elles s'ouvrent sur tes appareils connectés à ton réseau Tailscale, et nulle part ailleurs. Rien n'est ouvert sur Internet.
- Une sauvegarde chiffrée chaque nuit sur un autre disque.

**Ce que tu n'auras pas encore** : les agents d'IA sur Telegram. L'installeur te demande déjà tes règles pour eux (chapitre 7) et les garde, mais il n'installe aucun agent.

**Ce que ça coûte** : le PC, l'électricité et un disque de sauvegarde. Les applications proposées sont libres et gratuites. Tailscale a une offre gratuite pour un usage personnel : vérifie ses limites sur son site.

## 2. Un seul PC ou plusieurs machines ?

| | Un seul PC | Plusieurs machines (par exemple trois) |
|---|---|---|
| Pour qui | la plupart des gens | si tu manques de mémoire |
| Installation | ce guide, chapitres 3 à 6 | la même, plus le chapitre 12 |
| Si une machine tombe | tout s'arrête | ses applications s'arrêtent, les autres continuent. Si c'est la machine principale, plus rien n'est réglable jusqu'à son retour |
| Sauvegarde de ce guide | complète | ⚠️ seulement la machine principale |
| Essayé | ✅ en machine virtuelle | ⚠️ non testé |

**Conseil : commence avec un seul PC.** Tu pourras ajouter une machine plus tard.

## 3. Le matériel

| | Minimum | Conseillé |
|---|---|---|
| Processeur | 64 bits, 2 cœurs | 4 cœurs |
| Mémoire | 4 Go : une ou deux petites applications | 8 Go ; **16 Go pour Immich** (photos) |
| Disque | 40 Go libres | SSD de 500 Go ou plus |
| Réseau | Wi-Fi | câble |
| Sauvegarde | un disque USB | un disque USB plus grand que tes données |

Mémoire demandée par chaque application :

| Application | À quoi elle sert | Mémoire |
|---|---|---|
| Memos | notes rapides | 256 Mo |
| Vaultwarden | mots de passe | 256 Mo |
| Actual Budget | budget du foyer | 256 Mo |
| Dolibarr | devis et factures, simple | 1 Go |
| Paperless-ngx | papiers numérisés | 1,1 Go |
| Nextcloud | fichiers, agenda, contacts | 1,4 Go |
| Jellyfin | films et musique | 1,5 Go |
| PhotoPrism | photos, léger | 2 Go |
| Odoo | gestion d'entreprise complète | 2 Go |
| Immich | photos, comme iCloud | 5,2 Go |

L'installeur mesure ta mémoire et refuse ce qui ne tient pas.

## 4. Préparer le PC ⚠️ *non testé sur un vrai PC*

> **Attention : installer Ubuntu efface le disque choisi.** Copie d'abord tes fichiers ailleurs.

1. Télécharge **Ubuntu 24.04 LTS** (Server ou Desktop) sur `ubuntu.com` et mets-le sur une clé USB avec balenaEtcher ou Rufus.
2. Démarre le PC sur la clé (touche F2, F10, F12 ou Suppr au démarrage) et installe Ubuntu. Choisis un utilisateur et un mot de passe solide. Coche **« Installer le serveur OpenSSH »** si on te le propose.
3. Dans le BIOS, si l'option existe, active **le démarrage automatique après une coupure de courant**.
4. Sur un portable, empêche la mise en veille :
   ```sh
   sudo systemctl mask sleep.target suspend.target hibernate.target
   ```
5. Mets le système à jour et installe les outils :
   ```sh
   sudo apt update && sudo apt upgrade -y
   sudo apt install -y git curl python3-yaml openssh-client restic
   ```

**Tu dois voir** : la dernière commande finit sans ligne `E:`.
**Sinon** : `Could not resolve` veut dire que le PC n'a pas Internet. Vérifie le câble ou le Wi-Fi.

## 5. Ton réseau privé : Tailscale ⚠️ *non testé : il faut un vrai compte*

Tailscale relie tes appareils entre eux, même hors de chez toi.

1. Crée ton compte sur `tailscale.com`. **Active la double authentification** du compte Google, Apple ou Microsoft que tu utilises : ce compte est la clé de ta maison.
2. Dans la console Tailscale, page **DNS**, active **MagicDNS** puis **HTTPS Certificates**. Sans cela, les adresses `https://` ne marchent pas.
3. Sur le serveur, suis les instructions de `https://tailscale.com/download/linux`, puis :
   ```sh
   sudo tailscale up
   tailscale status
   ```
4. Installe l'application Tailscale sur ton téléphone et ton ordinateur, avec le même compte.
5. Dans la console, page **Machines**, menu du serveur, choisis **Disable key expiry**. Sinon le serveur se déconnectera tout seul au bout de quelques mois.

**Tu dois voir** : `tailscale status` affiche ton serveur et ton téléphone.
**Sinon** : relance `sudo tailscale up` et ouvre le lien affiché.

## 6. Installer

### 6.1 Récupérer les fichiers

```sh
git clone https://github.com/matteym/serveur-maison
cd serveur-maison
```

### 6.2 Voir le plan, sans rien changer ✅

```sh
./platform/installation/installer.sh --plan
```

Il regarde ta machine et te demande :
- à quoi va servir le serveur ;
- quelles applications installer (celles marquées ● tiennent en mémoire) ;
- tes règles pour les futurs agents (chapitre 7). Appuie sur Entrée pour garder les réglages proposés.

**Tu dois voir** : « ── Le plan ── », puis « Rien n'a été changé. »

| Message | Que faire |
|---|---|
| `Il faut Ubuntu` | le PC a un autre système : reprends le chapitre 4 |
| `Tailscale n'est pas connecté` | `sudo tailscale up` |
| `Il manque python3-yaml` | `sudo apt install python3-yaml` |
| `ne tient pas en mémoire` | choisis moins d'applications |

### 6.3 Installer ✅ *(essayé avec des réponses déjà écrites)*

```sh
./platform/installation/installer.sh
```

Réponds comme avant. Il propose aussi de garder tes coordonnées et une carte virtuelle : **appuie sur Entrée pour passer**, rien ne s'en sert aujourd'hui. À « Je le fais ? », réponds `oui`. Compte de 5 à 20 minutes selon ta connexion.

**Tu dois voir**, pour chaque application, une ligne comme `✓ Memos : https://ton-serveur.xxxx.ts.net:10443`, puis `✓ Terminé.` **Note ces adresses.**

**Sinon** : relance la même commande. Elle reprend où elle s'était arrêtée et ne refait pas ce qui est fait. Si `tailscale serve` a échoué, refais le point 2 du chapitre 5, puis relance.

### 6.4 Vérifier ✅

```sh
sudo k3s kubectl get nodes      # ta machine : Ready
sudo k3s kubectl get pods -A    # partout : Running ou Completed
```

Ouvre ensuite une des adresses sur ton téléphone, avec Tailscale allumé.

### 6.5 Première connexion

- Si l'application a un compte administrateur, l'installeur affiche la commande qui montre son mot de passe. Lance-la sur le serveur, puis range ce mot de passe dans ton gestionnaire.
- Sinon, **le premier compte créé devient souvent l'administrateur** : crée le tien tout de suite.

## 7. Droits et règles

**Aujourd'hui, une seule personne décide : toi.** Aucun agent n'est installé. Tes réponses sont gardées dans `~/.config/theseus/` pour le jour où ils le seront :

| Réglage | Ce qu'il veut dire |
|---|---|
| Actions à valider | ce qu'un agent ne pourra pas faire sans ton accord |
| Plafonds de dépense | le maximum par paiement et par mois. Chaque paiement demandera aussi ton visage ou ton doigt |
| Tes règles | des phrases comme « Jamais d'achat sans deux devis » |

Règles pour toi, dès maintenant :
- Ne donne accès à ton Tailscale qu'aux personnes de confiance. Pour partager une seule machine, utilise **Share** dans la console.
- N'ouvre **aucun port** sur ta box.
- Un mot de passe différent par application.

## 8. La sauvegarde ✅

**Sans elle, une panne de disque efface tout.** Branche un disque USB, puis trouve son dossier :

```sh
lsblk -o NAME,SIZE,LABEL,MOUNTPOINT
```

S'il n'a pas de dossier dans la dernière colonne, il faut le monter à chaque démarrage. ✅ *(essayé avec un disque virtuel)* Remplace `sdX1` par le nom vu au-dessus :

```sh
sudo mkdir -p /mnt/sauvegarde
echo "UUID=$(sudo blkid -s UUID -o value /dev/sdX1) /mnt/sauvegarde auto nofail 0 2" | sudo tee -a /etc/fstab
sudo systemctl daemon-reload && sudo mount -a && df -h /mnt/sauvegarde
```

Ensuite :

```sh
sudo ./platform/installation/sauvegarde.sh preparer /mnt/sauvegarde
sudo cat /etc/theseus-sauvegarde/mot-de-passe     # recopie-le sur papier, hors du serveur
sudo ./platform/installation/sauvegarde.sh faire
sudo ./platform/installation/sauvegarde.sh essai
```

La première commande `echo` suppose que le disque contient déjà un système de fichiers (c'est le cas d'un disque USB du commerce).

**Tu dois voir** : `✓ Sauvegarde faite`, puis `✓ … fichiers relus et vérifiés`.

Elle se refait chaque nuit à 3 h 30. Les applications s'arrêtent une ou deux minutes, pour que les données copiées soient cohérentes. Refais l'`essai` une fois par mois.

| Message | Que faire |
|---|---|
| `est sur le même disque que les données` | le disque USB n'est pas monté : reprends les commandes au-dessus |
| `le disque est-il branché ?` | rebranche-le, puis `sudo mount -a` |

**Revenir à la dernière sauvegarde**, sur la même machine ✅ :

```sh
sudo ./platform/installation/sauvegarde.sh rendre
```

L'état d'avant n'est pas effacé : le script dit où il est. **Sur un PC neuf, la restauration n'est pas testée** ⚠️ : garde l'ancien disque si tu le peux.

## 9. Tous les jours

| Tu veux | Commande |
|---|---|
| ouvrir une application | son adresse, avec Tailscale allumé |
| retrouver les adresses | `sudo tailscale serve status` |
| voir si tout marche | `sudo k3s kubectl get pods -A` |
| ajouter une application ⚠️ *non testé* | relance `installer.sh` et choisis **les anciennes et la nouvelle** |
| arrêter une application (données gardées) | `sudo k3s kubectl -n app-memos scale deploy --all --replicas=0` |
| la redémarrer | la même commande avec `--replicas=1` |
| voir la dernière sauvegarde | `systemctl status theseus-sauvegarde` |

Remplace `memos` par le nom de ton application, en minuscules.

## 10. En cas de panne

Après un redémarrage ou une sauvegarde, une application met une à deux minutes à répondre : attends avant de chercher.

**1. Une adresse ne s'ouvre pas.** Tailscale est-il allumé sur ton téléphone ? Sur le serveur :
```sh
tailscale status                 # sinon : sudo tailscale up
sudo tailscale serve status      # vide ? relance ./platform/installation/installer.sh --servir
```

**2. Une application est bloquée** (`Pending`, `CrashLoopBackOff`). Lis la fin du message, puis redémarre-la :
```sh
sudo k3s kubectl -n app-memos describe pods | tail -15
sudo k3s kubectl -n app-memos rollout restart deploy
```
`Insufficient memory` veut dire que la mémoire est pleine : arrête une autre application (chapitre 9).

**3. Le disque est plein.**
```sh
df -h /
sudo k3s crictl rmi --prune              # images qui ne servent plus
sudo journalctl --vacuum-size=500M       # vieux journaux
```
Ne supprime rien à la main dans `/var/lib/rancher` : tes données y sont.

**4. Rien ne répond après une coupure de courant.** Attends 5 minutes, puis :
```sh
systemctl is-active k3s                  # « active » attendu
sudo systemctl restart k3s
sudo journalctl -u k3s -n 30 --no-pager  # si ça ne suffit pas : la raison est ici
```

**5. La sauvegarde a échoué.**
```sh
sudo journalctl -u theseus-sauvegarde -n 20 --no-pager
df -h /mnt/sauvegarde
```
C'est presque toujours le disque : débranché, ou plein.

## 11. Mettre à jour, désinstaller

**Mettre à jour Ubuntu**, une fois par mois : `sudo apt update && sudo apt upgrade -y`, puis `sudo reboot` si on te le demande.

**Mettre à jour les applications** ⚠️ *non testé* : fais une sauvegarde, récupère la nouvelle version des fichiers (`git pull`), puis relance `installer.sh` avec les mêmes choix.

**Tout désinstaller** ✅. **Cette commande efface les données de toutes les applications** :
```sh
sudo /usr/local/bin/k3s-uninstall.sh
sudo tailscale serve reset
sudo systemctl disable --now theseus-sauvegarde.timer
rm -r ~/.config/theseus
```
Les sauvegardes restent sur le disque USB.

## 12. Plusieurs machines ⚠️ *non testé*

1. Prépare chaque machine comme aux chapitres 4 et 5, avec le même compte Tailscale et des noms différents.
2. La machine principale doit se connecter aux autres sans mot de passe. Depuis elle :
   ```sh
   ssh-keygen -t ed25519
   ssh-copy-id UTILISATEUR@AUTRE_MACHINE
   ```
3. Sur chaque autre machine, l'installeur a besoin de `sudo` sans mot de passe. C'est un droit fort : **retire-le après l'installation** en supprimant ce fichier.
   ```sh
   echo "$USER ALL=(ALL) NOPASSWD:ALL" | sudo tee /etc/sudoers.d/theseus
   ```
4. Sur la machine principale : `./platform/installation/installer.sh --utilisateur UTILISATEUR`. Choisis les machines qui la rejoignent, et celles qui gardent les données (câble et vrai disque de préférence, pas une carte SD).

Les données d'une application restent sur **une seule** machine : les autres n'en ont pas de copie.

## Licence

Apache-2.0 (fichier `LICENSE`) : tu peux utiliser, modifier et partager ces fichiers. Ils sont fournis **sans garantie** : tes données restent sous ta responsabilité, d'où le chapitre 8.

`platform/cluster/k3s-install.sh` vient du projet [k3s](https://github.com/k3s-io/k3s), sous la même licence. Chaque application installée garde la sienne, indiquée dans `platform/noyau/registre/applications.yaml`.
