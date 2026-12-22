"""What installer.sh does: scan, questions, plan, then the work. Nothing changes before the plan is accepted.

Two cases, told apart by the machine it runs on:
  no k3s here     a new cluster: k3s on this machine, the others join it, applications rendered by ../applications/appli
                  with their passwords in the cluster (encrypted at rest)
  k3s here        the cluster this repository runs: rules and applications go in a pull request, secrets in OpenBao
A secret is asked without echo, goes to its vault through standard input, and is never in an argument, a file, a log or the
answers kept for the next run.
"""
import argparse
import datetime
import getpass
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import re
import secrets
import shlex
import subprocess
import sys
import tempfile
import time

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
ANSWERS = pathlib.Path.home() / ".config/theseus/reponses.yaml"
LABEL = "node-restriction.kubernetes.io/"
PORT = 10443
USAGES = {"personnel": "Personnel (photos, papiers, mots de passe)", "famille": "Famille (partage, films, budget)", "pro": "Travail (fichiers, notes)", "entrepreneur": "Entreprise (devis, factures, clients)"}
DETAILS = {"NOM": "Nom et prénom", "ADRESSE": "Adresse postale", "TELEPHONE": "Téléphone", "MAIL": "Mail"}
PROBE = r"""
echo "systeme=$(. /etc/os-release; echo "$ID $VERSION_ID")"
echo "arch=$(uname -m)"
echo "coeurs=$(nproc)"
awk '/^MemTotal/{print "memoire=" int($2/1024)} /^MemAvailable/{print "libre=" int($2/1024)}' /proc/meminfo
echo "disque=$(df -BG --output=avail / | tail -1 | tr -dc 0-9)"
echo "gpu=$(ls /dev/nvidia0 /dev/kfd 2>/dev/null | head -1)"
echo "wifi=$(ip route show default 2>/dev/null | grep -c 'dev wl')"
if systemctl is-active -q k3s 2>/dev/null; then echo k3s=chef; elif systemctl is-active -q k3s-agent 2>/dev/null; then echo k3s=membre; else echo k3s=; fi
if [ "$(id -u)" = 0 ] || sudo -n true 2>/dev/null; then echo root=oui; else echo root=; fi
"""


class Stop(Exception):
    """What the owner must do first, said in one sentence."""


def tool(name, path):
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, importlib.machinery.SourceFileLoader(name, str(path))))
    module.__loader__.exec_module(module)
    return module


def run(*command, **options):
    options.setdefault("timeout", 900)
    if "input" not in options:
        options.setdefault("stdin", subprocess.DEVNULL)
    r = subprocess.run(command, text=True, capture_output=True, **options)
    if r.returncode:
        # its name only: a command line could be long, never secret (secrets go through the input)
        raise Stop(f"{command[0]} {command[1] if len(command) > 1 else ''} a échoué : {(r.stderr or r.stdout).strip()[-400:]}")
    return r.stdout.strip()


# ── the machines ──

class Machine:
    def __init__(self, name, ip, here, user=""):
        self.name, self.ip, self.here, self.user, self.facts = name, ip, here, user, {}

    def sh(self, script, root=False, timeout=900):
        """A script through standard input: nothing of it shows in the list of processes."""
        shell = ["sudo", *([] if self.here else ["-n"]), "sh", "-s"] if root and not (self.here and os.geteuid() == 0) else ["sh", "-s"]
        far = [] if self.here else ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6", "-o", "StrictHostKeyChecking=accept-new", *(["-l", self.user] if self.user else []), self.ip]
        return run(*far, *shell, input=script, timeout=timeout)

    def probe(self):
        self.facts = dict(line.split("=", 1) for line in self.sh(PROBE, timeout=40).splitlines() if "=" in line)
        for k in ("coeurs", "memoire", "libre", "disque", "wifi"):
            self.facts[k] = int(self.facts.get(k) or 0)
        return self

    def trouble(self):
        """Why it cannot join, or nothing."""
        f = self.facts
        if not f["systeme"].startswith("ubuntu "):
            return f"pas Ubuntu ({f['systeme']})"
        if not f["root"] and not self.here:
            return "sudo y demande un mot de passe"
        if f["memoire"] < 900 or f["disque"] < 8:
            return "trop petite (il faut 1 Go de mémoire et 8 Go de disque)"

    def line(self):
        f = self.facts
        extra = ", ".join(x for x in (f["arch"] != "x86_64" and f["arch"], f["gpu"] and "GPU", f["wifi"] and "Wi-Fi", f["k3s"] and "déjà dans un cluster") if x)
        return f"{self.name:22} {f['coeurs']:>2} cœurs  {f['memoire'] / 1024:5.1f} Go ({f['libre'] / 1024:.1f} libres)  {f['disque']:>5} Go de disque{'  ' + extra if extra else ''}"


def scan(user):
    """(machines, [(name, why not)]) of the tailnet: this one first."""
    state = json.loads(run("tailscale", "status", "--json"))
    if state.get("BackendState") != "Running":
        raise Stop("Tailscale n'est pas connecté : sudo tailscale up")
    v4 = lambda n: next(ip for ip in n["TailscaleIPs"] if "." in ip)
    short = lambda n: n["DNSName"].split(".")[0]
    found, apart = [Machine(short(state["Self"]), v4(state["Self"]), True)], []
    found[0].dns = state["Self"]["DNSName"].rstrip(".")
    for p in (state.get("Peer") or {}).values():
        if p["OS"] != "linux":
            continue
        if p["Online"]:
            found.append(Machine(short(p), v4(p), False, user))
        else:
            apart.append((short(p), "éteinte"))
    ready = []
    for m in found:
        try:
            why = m.probe().trouble()
        except (Stop, subprocess.TimeoutExpired, KeyError):
            why = "ne répond pas en SSH (ta clé y est-elle ? ssh-copy-id)"
        if why and m.here:
            raise Stop(f"Cette machine ne convient pas : {why}")
        apart.append((m.name, why)) if why else ready.append(m)
    return ready, apart


# ── what to install ──

def recommend(usages, rooms, catalogue):
    """For each need of these usages, the first application that fits: {name: machine}, and [(name, why not)].
    rooms: {machine: free MiB}; an application lives whole on one machine."""
    rooms, chosen, left = dict(rooms), {}, []
    roles = dict.fromkeys(a["role"] for a in catalogue.values() if set(a["usages"]) & set(usages))
    for role in roles:
        rivals = {n: a for n, a in catalogue.items() if a["role"] == role and set(a["usages"]) & set(usages)}
        if any(a.get("deja") for a in rivals.values()):
            continue
        for name, a in rivals.items():
            best = max(rooms, key=rooms.get, default=None)
            if best and rooms[best] >= a["memoire"]:
                chosen[name] = best
                rooms[best] -= a["memoire"]
                break
            left.append((name, f"demande {a['memoire']} Mo, il en reste {max(0, rooms.get(best, 0))}"))
    return chosen, left


def rooms(machines, storage, lead):
    """What k3s and Ubuntu leave to the applications: a tenth aside, and 1.2 GiB where the cluster is led."""
    return {m.name: int(m.facts["libre"] * 0.9) - (1200 if m is lead else 400) for m in machines if m.name in storage}


# ── the questions ──

def ask(text, default=""):
    try:
        return input(f"{text}{f' [{default}]' if default else ''} : ").strip() or default
    except EOFError:
        raise Stop("Il faut répondre aux questions, ou donner --reponses")


def yes(text, default=False):
    return ask(f"{text} (oui/non)", "oui" if default else "non").lower() in ("o", "oui", "y", "yes")


def choose(title, options, default):
    """Several of {key: text}, by their numbers."""
    print(f"\n{title}")
    keys = list(options)
    for i, k in enumerate(keys, 1):
        print(f"  {i}. {'●' if k in default else '○'} {options[k]}")
    while True:
        said = ask("Numéros séparés par des espaces, Entrée pour garder ●, 0 pour aucun")
        if not said:
            return [k for k in keys if k in default]
        picks = re.split(r"[\s,]+", said)
        if picks == ["0"]:
            return []
        if all(p.isdigit() and 1 <= int(p) <= len(keys) for p in picks):
            return [k for k in keys if str(keys.index(k) + 1) in picks]
        print("  Je n'ai pas compris.")


def luhn(number):
    digits = [int(c) for c in reversed(number)]
    return 13 <= len(digits) <= 19 and sum(d if i % 2 == 0 else sum(divmod(2 * d, 10)) for i, d in enumerate(digits)) % 10 == 0


def personal():
    """{key: value} the owner gives; nothing is shown while they type, nothing is kept elsewhere than in the vault."""
    print("\nTes coordonnées, pour les devis et les livraisons. Entrée pour passer. Rien ne s'affiche pendant que tu tapes.\n"
          "Un agent qui en a besoin te la demande à chaque fois dans Telegram, et ne la lit qu'une fois.")
    given = {f"PROFIL_{k}": v for k, text in DETAILS.items() if (v := getpass.getpass(f"  {text} : ").strip())}
    print("\nMoyen de paiement. Aucun agent ne peut le lire, et rien ne paie encore tout seul : il attend dans le coffre.\n"
          "Prends une carte virtuelle avec un plafond chez ta banque, jamais ta carte principale. Le code à 3 chiffres n'est jamais gardé.")
    while yes("  Enregistrer une carte virtuelle plafonnée ?"):
        number = re.sub(r"[\s-]", "", getpass.getpass("  Numéro : "))
        expiry = getpass.getpass("  Expiration (MM/AA) : ").strip()
        if number.isdigit() and luhn(number) and re.fullmatch(r"(0[1-9]|1[0-2])/\d\d", expiry):
            given["PROFIL_CARTE"] = json.dumps({"numero": number, "expiration": expiry})
            break
        print("  Numéro ou date faux, rien n'est gardé.")
    return given


def questions(machines, lead, existing, catalogue, actions, free, resumed=False):
    a = {}
    if not existing:
        others = {m.name: m.line() for m in machines if m is not lead and (not m.facts["k3s"] or resumed)}
        a["machines"] = choose("Quelles machines rejoignent celle-ci ?", others, others) if others else []
        inside = {m.name: m.line() for m in machines if m is lead or m.name in a["machines"]}
        a["stockage"] = choose("Lesquelles gardent les données ? (câble réseau et vrai disque de préférence)", inside, [lead.name]) or [lead.name]
        free = rooms(machines, a["stockage"], lead)
    a["usages"] = choose("À quoi va servir ce serveur ?", USAGES, ["personnel"])
    here = {n: x for n, x in catalogue.items() if not x.get("deja") and set(x["usages"]) & set(a["usages"])}
    advised, left = recommend(a["usages"], free, catalogue if existing else here)
    a["applications"] = choose(f"Applications conseillées (●) pour {sum(free.values()) / 1024:.1f} Go de mémoire disponibles",
                               {n: f"{x['titre']:15} {x['role']:14} {x['memoire']:>5} Mo  {x['resume']}" for n, x in here.items()}, advised) if here else []
    if not existing and (later := [x["titre"] for x in catalogue.values() if x.get("deja") and set(x["usages"]) & set(a["usages"])]):
        print(f"  (Pas encore installables sur un cluster neuf : {', '.join(later)})")
    for name, why in left:
        print(f"  ({catalogue[name]['titre']} n'est pas conseillée ici : {why})")

    free_actions = {n: x["description"].split(" : ")[0] for n, x in actions.items() if x["risque"] == "R0" and not x.get("usine")}
    a["accord"] = choose("Ce que les agents font sans toi aujourd'hui (tout est écrit dans le journal). Lesquelles doivent attendre ton accord ?", free_actions, [])
    print("\nPlafonds de dépense des agents, en euros. Chaque paiement demande en plus ton visage ou ton doigt.")
    top = actions["payer"]["plafond"]
    a["plafonds"] = {"payer": {k: number(f"  {text} (au plus {top[k]})", top[k]) for k, text in (("fois", "Par paiement"), ("mois", "Par mois"))}}
    print("\nTes règles, une par ligne, comme « Jamais d'achat sans deux devis ». Chaque agent les lit avant de travailler. Ligne vide pour finir.")
    a["metier"] = []
    while len(a["metier"]) < 20 and (rule := ask("  Règle")):
        a["metier"].append(rule[:300])
    return a


def number(text, top):
    while True:
        said = ask(text, str(top))
        if said.isdigit() and int(said) <= top:
            return int(said)
        print("  Un nombre entier, sans dépasser le plafond du registre.")


def check(a, machines, lead, existing, catalogue, actions, free):
    """The answers, from a file or not, hold together; the memory is counted again on what was really chosen."""
    names = {m.name for m in machines}
    wrong = [x for x in a["applications"] if x not in catalogue or catalogue[x].get("deja")] + [x for x in a["usages"] if x not in USAGES] + [x for x in a["accord"] if x not in actions]
    wrong += [] if existing else [x for x in a["machines"] + a["stockage"] if x not in names]
    if wrong:
        raise Stop(f"Réponses inconnues ici : {', '.join(wrong)}")
    if not existing:
        free = rooms([m for m in machines if m is lead or m.name in a["machines"]], a["stockage"], lead)
    free, place = dict(free), {}
    for n in sorted(a["applications"], key=lambda n: -catalogue[n]["memoire"]):
        best = max(free, key=free.get)
        if (ANSWERS.parent / "applications" / n / "appli.yaml").exists():   # already here, its memory is already counted
            place[n] = best
            continue
        if free[best] < catalogue[n]["memoire"]:
            raise Stop(f"{catalogue[n]['titre']} ne tient pas en mémoire avec le reste ({catalogue[n]['memoire']} Mo demandés, {max(0, free[best])} libres). Enlève une application ou ajoute une machine.")
        free[best] -= catalogue[n]["memoire"]
        place[n] = best
    return place


def rules(a):
    return yaml.safe_dump({k: a[k] for k in ("usages", "accord", "plafonds", "metier")}, allow_unicode=True, sort_keys=False)


# ── a new cluster ──

def join(machine, lead, token, version, script):
    """k3s on one machine, over Tailscale only: its traffic between machines is WireGuard, twice."""
    common = f"--node-ip={machine.ip} --node-name={machine.name}"
    if machine is lead:
        # the secrets are encrypted in its database; Traefik and the load balancer would open ports on every network
        words = f"server {common} --flannel-iface=tailscale0 --flannel-backend=wireguard-native --secrets-encryption --disable=traefik --disable=servicelb --write-kubeconfig-mode=600 --tls-san={lead.dns}"
        env = {}
    else:
        words, env = f"agent {common} --flannel-iface=tailscale0", {"K3S_URL": f"https://{lead.ip}:6443", "K3S_TOKEN": token}
    env |= {"INSTALL_K3S_VERSION": version, "INSTALL_K3S_EXEC": words}
    machine.sh("".join(f"export {k}={shlex.quote(v)}\n" for k, v in env.items()) + script, root=True)


def kube(lead, *command, input=None):
    text = shlex.join(["k3s", "kubectl", *command])
    return lead.sh(text if input is None else f"{text} <<'FIN_DU_TEXTE'\n{input}\nFIN_DU_TEXTE\n", root=True)


def secret(lead, space, name, wanted):
    """A Secret made once: what exists is kept (a database holds its password)."""
    kube(lead, "apply", "-f", "-", input=json.dumps({"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": space}}))
    if not kube(lead, "-n", space, "get", "secret", name, "--ignore-not-found", "-o", "name"):
        kube(lead, "create", "-f", "-", input=json.dumps({"apiVersion": "v1", "kind": "Secret", "metadata": {"name": name, "namespace": space}, "stringData": wanted}))


def new_cluster(a, machines, lead, given):
    name, version, digest = tool("serveurs", ROOT / "platform/cluster/serveurs.py").INSTALLER
    script = (ROOT / "platform/cluster" / name).read_text()
    if hashlib.sha256(script.encode()).hexdigest() != digest:
        raise Stop("Le script d'installation de k3s a changé : je ne le lance pas")
    say(f"k3s {version} sur {lead.name}")
    join(lead, lead, "", version, script)
    token = lead.sh("cat /var/lib/rancher/k3s/server/node-token", root=True)
    inside = [m for m in machines if m.name in a["machines"]]
    for m in inside:
        say(f"{m.name} rejoint le cluster")
        join(m, lead, token, version, script)
    for m in [lead, *inside]:
        wait(f"{m.name} est prête", lambda: "True" in kube(lead, "get", "node", m.name, "-o", "jsonpath={.status.conditions[?(@.type==\"Ready\")].status}"))
        kube(lead, "label", "node", m.name, "--overwrite", f"{LABEL}compute=true", *([f"{LABEL}storage=true"] if m.name in a["stockage"] else []))
    if given:
        say("Tes coordonnées, dans le coffre du cluster")
        kube(lead, "apply", "-f", "-", input=json.dumps({"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": "coffre"}}))
        kube(lead, "apply", "--server-side", "-f", "-", input=json.dumps({"apiVersion": "v1", "kind": "Secret", "metadata": {"name": "profil", "namespace": "coffre"}, "stringData": given}))
    kept = ANSWERS.parent / "applications"
    for i, app in enumerate(a["applications"]):
        about = kept / app / "appli.yaml"
        used = [yaml.safe_load(f.read_text())["acces"] for f in kept.glob("*/appli.yaml")]
        port = yaml.safe_load(about.read_text())["acces"] if about.exists() else max([PORT - 1, *used]) + 1
        say(f"{app} : images, mots de passe, démarrage")
        run(sys.executable, "-I", str(ROOT / "platform/applications/appli"), "rendre", app, "--vers", str(kept / app), "--coffre", "direct", "--adresse", lead.dns, "--port", str(port))
        d = yaml.safe_load(about.read_text())
        if d["secrets"]:
            secret(lead, d["espace"], app, {s: secrets.token_hex(24) for s in d["secrets"]})
        kube(lead, "-n", d["espace"], "apply", "-f", "-", input=(kept / app / "manifestes.yaml").read_text())
        serve(lead, d)
    return kept


def wait(what, test, minutes=15):
    for _ in range(minutes * 12):
        try:
            if test():
                return
        except Stop:
            pass
        time.sleep(5)
    raise Stop(f"{what} : toujours pas après {minutes} minutes. Relance le script, il reprend où il en était.")


def serve(lead, d):
    """Its pods answer, then its address opens on the tailnet, and nowhere else."""
    def ready():
        pods = json.loads(kube(lead, "-n", d["espace"], "get", "deploy", "-o", "json"))["items"]
        return pods and all(p["status"].get("availableReplicas", 0) >= p["spec"]["replicas"] for p in pods)
    wait(f"{d['titre']} démarre", ready)
    ip = kube(lead, "-n", d["espace"], "get", "service", d["service"], "-o", "jsonpath={.spec.clusterIP}")
    if not re.fullmatch(r"[\d.]+", ip):
        raise Stop(f"{d['titre']} n'a pas d'adresse dans le cluster")
    lead.sh(f"tailscale serve --bg --https={int(d['acces'])} http://{ip}:80", root=True)
    say(f"{d['titre']} : https://{lead.dns}:{d['acces']}")
    if admin := next((s for s in d["secrets"] if "ADMIN" in s), None):
        print(f"    mot de passe admin, à lire sur cette machine : sudo k3s kubectl -n {d['espace']} get secret {d['nom']} -o jsonpath='{{.data.{admin}}}' | base64 -d")


# ── the cluster of this repository ──

def pull_request(a, lead, given):
    for key, value in given.items():
        run("osecrets", "set", key, input=value)
        say(f"{key} est dans OpenBao")
    branch = f"installation-{datetime.datetime.now():%Y%m%d-%H%M}"
    git = lambda *c, at=ROOT: run("git", "-C", str(at), *c)
    git("fetch", "-q", "origin", "main")
    with tempfile.TemporaryDirectory() as folder:
        copy = pathlib.Path(folder) / "copie"
        git("worktree", "add", "-q", "-b", branch, str(copy), "origin/main")
        try:
            file = copy / "platform/noyau/registre/regles.yaml"
            head = "".join(l for l in file.read_text().splitlines(True) if l.startswith("#"))
            file.write_text(head + rules(a))
            for app in a["applications"]:
                if not (copy / "apps" / app).exists():
                    say(f"{app} : manifestes et mots de passe")
                    run(sys.executable, "-I", str(copy / "platform/applications/appli"), "ajouter", app, "--adresse", lead.dns, cwd=copy)
                    d = yaml.safe_load((copy / "apps" / app / "appli.yaml").read_text())
                    known = run("osecrets", "--app", d["espace"], "list").split()
                    for s in d["secrets"]:
                        if s not in known:
                            run("osecrets", "--app", d["espace"], "set", s, input=secrets.token_hex(24))
            git("add", "-A", at=copy)
            if not git("status", "--porcelain", at=copy):
                return say("Rien à changer dans le dépôt")
            git("commit", "-qm", "Rules and applications chosen with installer.sh", at=copy)
            git("push", "-q", "-u", "origin", branch, at=copy)
            say("Demande de fusion : " + run("gh", "pr", "create", "--head", branch, "--title", "Rules and applications chosen with installer.sh", "--body", "Made by `platform/installation/installer.sh`. Once merged: `installer.sh --servir`.", cwd=copy))
        finally:
            git("worktree", "remove", "--force", str(copy))
    print("  Une fois fusionnée, Flux installe (10 minutes au plus). Ensuite : installer.sh --servir")


# ── the whole ──

def say(text):
    print(f"✓ {text}", flush=True)


def plan(a, place, machines, lead, existing, catalogue, given):
    print("\n── Le plan ──")
    if existing:
        print(f"Cluster déjà en service sur {lead.name} : je n'y touche pas directement, tout passe par une demande de fusion.")
    else:
        print(f"Nouveau cluster k3s, mené par {lead.name}" + (f", avec {', '.join(a['machines'])}" if a["machines"] else "") + f". Données sur : {', '.join(a['stockage'])}.")
    for n, where in place.items():
        print(f"  + {catalogue[n]['titre']} ({catalogue[n]['memoire']} Mo) sur {where}, privée, sur Tailscale")
    print(f"Attendent ton accord en plus du registre : {', '.join(a['accord']) or 'rien'}")
    print("Dépenses : {fois} € par paiement, {mois} € par mois, avec ton visage à chaque fois".format(**a["plafonds"]["payer"]))
    print(f"Tes règles : {len(a['metier'])}. Coffre : {', '.join(given) or 'rien de nouveau'}")
    if not existing:
        print("Pas encore installés sur un cluster neuf : le bot, les agents et l'usine.")


def main(argv=None):
    p = argparse.ArgumentParser(prog="installer.sh", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--plan", action="store_true", help="only the plan")
    p.add_argument("--reponses", type=pathlib.Path, help="answers of an earlier run, no question")
    p.add_argument("--oui", action="store_true", help="with --reponses: do it")
    p.add_argument("--servir", action="store_true", help="publish the applications merged since")
    p.add_argument("--utilisateur", default="", help="SSH user on the other machines")
    o = p.parse_args(argv)
    catalogue = yaml.safe_load((ROOT / "platform/noyau/registre/applications.yaml").read_text())
    actions = yaml.safe_load((ROOT / "platform/noyau/registre/actions.yaml").read_text())
    print("Je regarde les machines de ton Tailscale...")
    machines, apart = scan(o.utilisateur)
    lead = machines[0]
    for m in machines:
        print("  " + m.line())
    for name, why in apart:
        print(f"  {name:22} mise de côté : {why}")
    if lead.facts["k3s"] == "membre":
        raise Stop("Cette machine suit déjà un autre cluster : lance le script sur celle qui le mène")
    # k3s put here by this script is still "new": it goes on where it stopped
    mark = ANSWERS.parent / "cluster-neuf"
    existing = lead.facts["k3s"] == "chef" and not mark.exists()
    if o.servir:
        for file in sorted((ROOT / "apps").glob("*/appli.yaml") if existing else (ANSWERS.parent / "applications").glob("*/appli.yaml")):
            d = yaml.safe_load(file.read_text())
            if not d["arretee"]:
                serve(lead, d)
        return
    free = {lead.name: tool("appli", ROOT / "platform/applications/appli").room(0)} if existing else {}
    if o.reponses:
        a, given = yaml.safe_load(o.reponses.read_text()), {}
    else:
        a = questions(machines, lead, existing, catalogue, actions, free, mark.exists())
        given = {} if o.plan else personal()
    place = check(a, machines, lead, existing, catalogue, actions, free)
    plan(a, place, machines, lead, existing, catalogue, given)
    if o.plan or (o.reponses and not o.oui) or (not o.reponses and not yes("\nJe le fais ?")):
        print("Rien n'a été changé.")
        return
    ANSWERS.parent.mkdir(parents=True, exist_ok=True)
    if not o.reponses:
        ANSWERS.write_text(yaml.safe_dump(a, allow_unicode=True, sort_keys=False))
        print(f"Tes réponses, sans aucun secret : {ANSWERS}")
    if existing:
        return pull_request(a, lead, given)
    mark.touch()
    new_cluster(a, machines, lead, given)
    (ANSWERS.parent / "regles.yaml").write_text(rules(a))
    say("Terminé. Relancer ce script ne refait que ce qui manque.")


if __name__ == "__main__":
    try:
        main()
    except Stop as e:
        sys.exit(f"✗ {e}")
    except KeyboardInterrupt:
        sys.exit("\nArrêté. Relance le script pour reprendre.")
