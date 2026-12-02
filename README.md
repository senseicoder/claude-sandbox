# claude-sandbox

Exécution de Claude Code dans un conteneur Docker isolé, avec système de fichiers en lecture seule, capacités Linux réduites au minimum et volumes montés depuis le disque hôte.

**Repos liés :**
- Ce repo : https://github.com/senseicoder/claude-sandbox
- Services MCP (Gmail, Drive, Calendar, Jira, IMAP, Freebox, infra) : https://github.com/senseicoder/mcp-services

## Objectif de sécurité

En cas de compromission de l'instance Claude Code (injection de prompt, MCP malveillant, outil détourné), le conteneur limite les dégâts :

- le système de fichiers du conteneur est **en lecture seule** — aucune écriture possible hors volumes explicitement montés
- le processus tourne en **utilisateur non privilégié** (uid 1000, sans sudo)
- **toutes les capacités Linux sont supprimées** (`--cap-drop ALL`) — pas de bind port < 1024, pas de montage, pas de manipulation de processus
- pas de `--privileged`
- **réseau limité aux seuls services MCP** (`mcp-sandbox-net`, internal) — aucun accès Internet direct, aucun accès à un service du poste hôte. Seule sortie autorisée : `api.anthropic.com`, via un proxy dédié (`egress-proxy`). Voir `docs/adr/ADR-001-isolation-reseau-mcp-net.md`.

## Ce qui est accessible depuis le conteneur

| Volume hôte | Point de montage | Mode |
|---|---|---|
| `~/.claude/` | `/home/user/.claude/` | rw — config, mémoire, sessions |
| `config/mcp.json` | `/home/user/.claude.json` | ro — MCP servis en réseau par `mcp-services` |
| `~/www/` | `/home/cedric/www/` | rw — code, chemin identique à l'hôte (voir ADR-003) |
| `~/Sync/Central/Dossiers/obsidian/` | `/home/cedric/Sync/Central/Dossiers/obsidian/` | rw — vault Obsidian, chemin identique à l'hôte |
| `~/Work/cnt/claude-sandbox/` | `/exchange/` | rw — dossier d'échange (convention `~/Work/cnt/<nom-conteneur>`, réutilisable pour d'autres sandbox) |

Les répertoires système du conteneur (`/usr`, `/bin`, `/etc`, `/lib`) sont en lecture seule.
Les écritures nécessaires au runtime (logs, tmp) sont servies par des tmpfs en mémoire.

**Pourquoi des chemins identiques à l'hôte pour `www` et le vault Obsidian** : de nombreux fichiers (`CLAUDE.md`, pages wiki, `orga.perso.md`/`orga.claude.md`) référencent des chemins absolus entre eux ou vers des scripts. Les monter sous un nom générique (`/workspace`) casserait ces références dès que Claude les suit à l'intérieur du sandbox.

## Prérequis

- Docker ≥ 20.10
- `mcp-services` déjà lancé (au moins les services référencés dans `config/mcp.json`) — `claude-sandbox` ne fait que les consommer, il ne les démarre pas
- Dossiers à créer sur l'hôte avant le premier lancement :
  ```bash
  mkdir -p ~/Work/cnt/claude-sandbox
  ```
- Clé API Anthropic dans l'environnement : `export ANTHROPIC_API_KEY=sk-...`

## Utilisation rapide

```bash
# Construire les images (claude + egress-proxy)
docker compose -f docker/compose.yml build

# Lancer une session Claude Code
./scripts/run.sh
```

## Variante « infra » (isolée, abonnement)

Claude isolé pour le travail d'infrastructure : les serveurs ne sont joignables que par le MCP
`mcp-infra` ; ni SSH, ni Ansible, ni inventaire, ni clé Git, ni jeton GitHub, ni `~/www/c`, ni
vault dans le conteneur ; `~/www/e` en écriture (commits locaux, jamais de push). MCP :
`mcp-infra`, Google pro, Jira, GitHub (`config/mcp-infra.json`). GitHub passe par une instance dédiée restreinte (sans merge), lancée seulement si le jeton à grain fin de la variante est déposé : procédure et test dans `docs/adr/ADR-005-github-restreint.md` et `scripts/test-github-restreint.sh`.
Détail et choix : `docs/adr/ADR-004-variante-infra.md`.

```bash
# 1. Une seule fois, sur l'hôte : connecter le profil dédié par abonnement (pas de clé API)
CLAUDE_CONFIG_DIR=~/.claude-infra claude     # puis /login, puis /exit

# 2. Construire les images (comme la variante générale)
docker compose -f docker/compose.infra.yml build

# 3. Lancer une session
./scripts/run-infra.sh
```

Échanges de fichiers : `~/Work/cnt/claude-sandbox-infra` (hôte) ↔ `/exchange` (conteneur).

Scripts de collecte non couverts par `mcp-infra` : le Claude isolé les dépose directement dans
`~/Sync/Central/Dossiers/claude/data/infra-audit/` (même chemin dans le conteneur, écriture ;
`.runner/` en lecture seule) et y lit les `.log`. **Le lancement reste à l'opérateur, depuis
`infra-run` sur l'hôte.** Vérification du montage : `./scripts/test-infra-audit.sh`. Profil
déjà créé : recopier à la main `config/CLAUDE-infra.md` dans `~/.claude-infra/CLAUDE.md`
(le modèle n'est copié qu'au premier lancement). Détail : `docs/adr/ADR-006-scripts-infra-audit-pour-infra-run.md`.

Outils de supervision et de déploiement (Grafana, Alertmanager, GoAlert, Semaphore) **en
lecture seule** : par le relais `supervision-ro` (`http://supervision-ro:8091…8094`), qui
détient jetons et certificat client et ne laisse passer que les lectures. Configuration hors
dépôt (`~/.config/claude-sandbox-infra/`, modèle `config/supervision.env.exemple`), comptes
à créer et procédure : `docs/adr/ADR-007-supervision-lecture-seule.md`. Test :
`./scripts/test-supervision.sh`.

## Lanceur `externe-run` — contenu externe en automatique (ADR-008)

Pour les **traitements automatiques** (cron, worker, script) qui reçoivent un contenu de
tiers — message de joueur, mail reçu, page web, issue d'un inconnu. Ce n'est pas une session
de travail : une consigne, des données, un schéma de sortie ; un objet JSON validé en retour.

```bash
scripts/externe-run --consigne consigne.md --donnees donnees.txt --schema sortie.schema.json \
                    [--base dossier-faq/] [--delai 120] [--appelant <nom>]
```

Chaque appel tourne dans un conteneur éphémère **sans montage, sans outil, sans MCP, sans
contexte**, compte Claude dédié, réseau interne avec l'API Anthropic pour seule sortie. Les
données sont nettoyées (caractères invisibles) et placées entre délimiteurs à nonce
aléatoire ; la FAQ éventuelle est incluse dans le prompt. Le lanceur impose deux champs de
sortie : `injection` (alerte et code 6 : ne rien publier) et `faq_propositions` (écrites dans
`claude/data/externe/faq-propositions.jsonl`, jamais appliquées).

| Code | Sens |
|------|------|
| 0 | sortie validée sur stdout |
| 2 | entrée invalide |
| 3 | isolation en défaut — rien n'est envoyé |
| 4 | délai dépassé |
| 5 | sortie rejetée (non JSON, hors schéma) |
| 6 | injection signalée — ne rien publier |
| 7 | échec du modèle (authentification, quota) |

Mise en place (une fois) :

```bash
# 1. Compte Claude dédié (jamais un profil Juiz) : sur l'hôte, connecté à ce compte
claude setup-token          # copier le jeton affiché
install -d -m 0700 /home/cedric/.config/claude-externe
install -m 0600 /dev/null /home/cedric/.config/claude-externe/jeton   # puis y coller le jeton
# 2. Image, réseau interne et proxy
docker build -f docker/externe/Dockerfile -t claude-sandbox/externe:latest .
docker compose -f docker/externe/compose.yml up -d
# 3. Tests sans réseau, puis batterie d'injection sur le vrai modèle
python3 -m unittest discover -s tests/externe -v
python3 tests/externe/batterie_reelle.py --repetitions 3
```

Détail, contrôles d'isolation et alternatives écartées : `docs/adr/ADR-008-contenu-externe-automatique.md`.

## Architecture

```
claude-sandbox/
├── docker/
│   ├── Dockerfile          # image claude, non privilégiée, read-only
│   ├── compose.yml         # volumes, réseaux, caps, security opts
│   ├── externe/            # lanceur externe-run (ADR-008) : image, point d'entrée, réseau + proxy
│   └── egress-proxy/
│       ├── Dockerfile      # squid minimal
│       └── squid.conf      # ACL : uniquement api.anthropic.com
├── docs/adr/                # décisions d'architecture (ADR-001 à ADR-008)
├── mcp/
│   └── README.md
├── scripts/
│   ├── run.sh               # wrapper de lancement
│   ├── externe-run          # contenu externe en automatique (ADR-008)
│   └── verifier-isolation-externe  # contrôle exécuté dans le conteneur à chaque appel
├── tests/externe/           # tests sans réseau, modèle simulé, batterie d'injection
└── CLAUDE.md                 # instructions pour Claude dans le conteneur
```

## Modèle de menace

Ce sandbox protège contre :
- **Écriture non autorisée** sur le disque hôte hors volumes montés
- **Escalade de privilèges** via capabilities Linux
- **Exfiltration réseau** — isolation totale sauf `mcp-net` interne et `api.anthropic.com` via proxy dédié
- **Persistence** : le conteneur est éphémère, seuls les volumes montés persistent

Ce sandbox ne protège **pas** contre :
- Exfiltration de données via les volumes montés (lecture/écriture autorisée sur `~/www` et le vault Obsidian entiers)
- Compromission via un MCP ayant accès réseau (les services `mcp-services` gardent, eux, un accès Internet propre)

Voir `SECURITY.md` pour le détail risque par risque.
