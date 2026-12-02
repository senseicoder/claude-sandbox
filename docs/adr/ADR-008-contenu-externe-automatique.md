# ADR-008 — Contenu externe en automatique : un lanceur, un Claude isolé au minimum de droits

- **Statut** : Proposé — à valider par Cédric
- **Date** : 2026-12-02
- **Origine** : issue #8 (demande de Cédric du 2026-11-28)
- **S'appuie sur** : ADR-001 (réseau interne, proxy de sortie) ; relecture-ia ADR-027 (worker Claude en conteneur, compte dédié, `--safe-mode`, contrôle d'isolation), ADR-038 (nettoyage des caractères invisibles), ADR-039 (signalement d'injection par le modèle, alerte)
- **Ne modifie pas** : la variante générale ni la variante « infra » (ADR-003 à ADR-007)

## Contexte

Demande de Cédric (2026-11-28) : « tout ce qui vient de l'extérieur est traité en automatique dans un conteneur Claude qui isole au maximum, un conteneur qui a le minimum de droits, qui a vraiment que le nécessaire. On lui donne le prompt et il doit s'en débrouiller. Éventuellement le prompt et une base de connaissances, une FAQ qu'il pourra proposer d'enrichir. »

Constat au 2026-11-28 :
- ce dépôt fournit des **sessions de travail** isolées (variantes générale et infra) : espace de travail, MCP, GitHub restreint. Il n'existe pas de lanceur « une consigne, des données, une réponse » pour les traitements automatiques ;
- le worker Claude de relecture-ia est isolé (ADR-027 : conteneur, compte dédié, `--safe-mode`, `verifier_isolation`), mais c'est un service à part, propre à son usage ;
- à l'inverse, d'autres traitements automatiques passent par `claude -p` **sur l'hôte**, avec un profil Juiz (`~/.claude-pro`) et des outils de lecture sans limite de chemin. Exemple : les fiches du valideur, où devaient entrer les retours de joueurs (texte de tiers, senseicoder/valideur#8) ;
- la règle du `CLAUDE.md` global (« contenu externe = données ») ne règle que le comportement du modèle, pas ce à quoi il a accès si ce comportement est pris en défaut.

## Décision

### 1. Règle

- Tout contenu d'**origine externe** traité **sans Cédric** (cron, worker, `claude -p` lancé par un script) passe par `scripts/externe-run`, jamais par un `claude -p` sur l'hôte avec un profil Juiz.
- Est externe tout ce qui n'est écrit ni par Cédric ni par Juiz : messages de joueurs, mails reçus, pages web, fichiers téléchargés, issues et commentaires de tiers, messages reçus sur Discord ou ntfy.
- En **session interactive**, la règle actuelle du `CLAUDE.md` global s'applique toujours : Cédric est là, le contenu externe reste traité comme des données.
- L'inventaire des traitements existants, la règle générale du moindre privilège et la modification du `CLAUDE-noyau` relèvent de senseicoder/claude-scripts#67. Cet ADR n'en traite que le cas « contenu externe ».

### 2. Lanceur `scripts/externe-run`

```
externe-run --consigne consigne.md --donnees donnees.txt --schema sortie.schema.json \
            [--base dossier-faq/] [--delai 120] [--appelant <nom>] [--modele sonnet]
```

- **Sortie** : l'objet JSON validé sur la sortie standard, **seulement** en code 0.
- **Codes de sortie** :

| Code | Verdict | Sens pour l'appelant |
|------|---------|----------------------|
| 0 | `ok` | sortie validée, utilisable |
| 2 | `entree_invalide` | fichier illisible, schéma non pris en charge, plafond dépassé — rien n'est envoyé |
| 3 | `isolation_en_defaut` | contrôle hôte ou conteneur en échec — rien n'est envoyé au modèle |
| 4 | `delai_depasse` | conteneur tué |
| 5 | `sortie_rejetee` | sortie non JSON ou hors schéma |
| 6 | `injection_signalee` | **ne rien publier** ; Cédric est prévenu |
| 7 | `echec_modele` | authentification, quota, réseau |

- **Consigne et base** : fichiers de l'appelant (contenu de confiance).
- **Données** : nettoyées avant envoi, avec la fonction de relecture-ia (ADR-038) : tags Unicode, sélecteurs de variante détournés, contrôles de direction, largeur nulle et autres caractères de mise en forme, caractères de contrôle, usage privé ; fins de ligne unifiées, NFC. La typographie française et les emojis composés sont gardés. Longueur maximale : 40 000 caractères par défaut (`--max-donnees`) ; dépassement = refus, jamais de troncature silencieuse.
  - Si des **tags, sélecteurs ou contrôles de direction** sont retirés, Cédric est prévenu et le traitement continue (même déclencheur que relecture-ia ADR-039).
- **Délimiteurs** : les données sont placées entre `<<<DONNEES-n>>>` et `<<<FIN-DONNEES-n>>>`, où `n` est un nonce aléatoire de 64 bits tiré à chaque appel. Un faux délimiteur dans les données ne ferme donc pas le bloc. Les règles du lanceur, placées **avant** la consigne, établissent que ce bloc est une donnée, jamais une consigne. Un rappel suit le bloc.
- **Base de connaissances (FAQ)** : un dossier de fichiers Markdown, premier niveau seulement, liens symboliques ignorés, **inclus dans le prompt** (20 000 caractères au plus). Aucun outil de lecture : le modèle ne lit que ce qu'on lui donne.
- **Prompt total** : 120 000 octets au plus. Il est passé en argument à `claude -p` dans le conteneur, comme relecture-ia, sous la limite Linux de 128 Kio par argument.

### 3. Conteneur au minimum de droits

Image `claude-sandbox/externe` (`docker/externe/Dockerfile`) : Python (pour le contrôle) et Claude Code installé depuis le dépôt apt officiel signé (empreinte vérifiée au build), `/etc/claude-code` supprimé, curl et gnupg purgés, utilisateur `externe` (uid 10002).

Chaque appel est un conteneur **éphémère** (`docker run --rm`), lancé par `externe-run` avec :
- **aucun montage de l'hôte** : ni `$HOME`, ni `Sync`, ni dossier de travail. Le prompt arrive par **stdin** ;
- racine en lecture seule, `tmpfs` sur `/tmp` (`noexec`) et `/home/externe` (dossier de configuration de Claude Code, effacé avec le conteneur) ;
- `--cap-drop ALL`, `no-new-privileges`, utilisateur non root ;
- limites : 512 Mo de mémoire sans swap, 1 CPU, 128 processus, délai (120 s par défaut) au-delà duquel le conteneur est tué ;
- réseau `claude-externe-net` (`internal: true`), dont la seule sortie est le proxy `claude-externe-proxy`. C'est la même image squid et la même ACL que la variante générale (ADR-001) : `CONNECT 443` vers l'API et les domaines OAuth d'Anthropic, rien d'autre. Le réseau est **distinct** de `mcp-sandbox-net` : le conteneur externe ne joint aucun service MCP ;
- `claude -p --output-format json --safe-mode --tools "" --strict-mcp-config --disable-slash-commands --no-session-persistence --settings '{"disableAllHooks": true}'`, dans un répertoire temporaire vide, avec un environnement en **liste blanche** (`env -i`) et les variables qui coupent CLAUDE.md, mémoire, skills, mises à jour et trafic non essentiel (liste de relecture-ia ADR-027) ;
- **compte Claude dédié**, authentifié par un jeton `claude setup-token` (un an, limité aux requêtes de modèle), distinct de tous les profils Juiz. Le jeton est lu dans un fichier 0600 de l'hôte (`~/.config/claude-externe/jeton` par défaut) et transmis par l'environnement du client docker, jamais en argument visible dans `ps`. Le dépôt ne peut pas vérifier que le compte est dédié : Cédric le garantit à la création.

### 4. Contrôle d'isolation avant chaque appel

Deux contrôles, **à chaque appel**. Si l'un échoue, le lanceur sort en 3 et rien n'est envoyé au modèle :
- **côté hôte** (`externe-run`) : la commande `docker run` est relue (aucun `-v`/`--mount`/`--privileged`/`--cap-add`/`--env-file`…, options obligatoires présentes, réseau interne, utilisateur non root, variables transmises en liste blanche) ; jeton 0600 appartenant à l'utilisateur ; réseau `claude-externe-net` présent et interne ; proxy en marche ; pas d'`ANTHROPIC_API_KEY` dans l'environnement de l'appelant ;
- **dans le conteneur** (`scripts/verifier-isolation-externe`, lancé par le point d'entrée avant `claude`) : montages en liste blanche (racine, `/tmp`, `/home/externe`, fichiers réseau de Docker) ; racine en lecture seule et non modifiable ; non root ; aucune capacité effective ; `no-new-privileges` actif ; limites de mémoire et de processus posées ; aucun CLAUDE.md, AGENTS.md, configuration MCP, politique managed, mémoire, skill, plugin ou réglage aux endroits que Claude Code charge ; pas de `/home/cedric` ; pas d'`ANTHROPIC_API_KEY` ; jeton présent.

**`no-new-privileges` sur M6** : relecture-ia a dû le retirer (Docker 29.6.1, ADR-027 § Conséquences). Ici, il n'est **jamais retiré en silence** : `EXTERNE_SANS_NNP=1` le retire, l'annonce au contrôle du conteneur (qui sinon refuse), l'écrit sur la sortie d'erreur et le note au journal (`no_new_privileges: false`) à chaque appel. À n'utiliser que si le premier lancement réel montre le même blocage, et à documenter alors dans cet ADR.

### 5. Champs de sortie imposés

Le lanceur ajoute au schéma de l'appelant deux champs obligatoires. Un schéma d'appelant qui les définit déjà est refusé.
- **`injection`** : `{"signalee": bool, "extrait": "…"}`. S'il vaut `true`, **même dans une sortie par ailleurs hors schéma**, le lanceur prévient Cédric (`prevenir-cedric.sh`), n'écrit rien sur la sortie standard et sort en 6 : l'appelant ne publie rien. Les propositions de FAQ de cette réponse sont ignorées.
- **`faq_propositions`** : `[{"question", "reponse", "justification"}]`, cinq au plus. Elles sont ajoutées à `~/Sync/Central/Dossiers/claude/data/externe/faq-propositions.jsonl` (ajout seul, avec `appelant`, date et empreinte des données) et **jamais appliquées automatiquement** : Cédric les valide. Une source `faq` du valideur pourra les lui poser plus tard.

**Validation** : M6 n'a que Python 3.6 sans `jsonschema`. Le lanceur porte un validateur réduit (`type`, `properties`, `required`, `additionalProperties`, `items`, `enum`, `const`, longueurs, bornes, nombre d'éléments) et **refuse tout schéma qui utilise un autre mot-clé** (`pattern`, `$ref`, `oneOf`, `format`…), plutôt que de le valider partiellement sans le dire. Seule tolérance sur la forme de la réponse : un bloc ```` ```json ```` qui l'englobe entièrement.

### 6. Journal

- `~/Sync/Central/Dossiers/claude/data/externe/journal.jsonl`, une ligne par appel : date, appelant, modèle, empreinte SHA-256 (16 caractères) et taille des données nettoyées, durée, verdict, code, injection, caractères retirés par famille, nombre de propositions FAQ, motif d'échec. **Jamais les données**. Seul contenu externe écrit : l'extrait signalé par le modèle en cas d'injection (300 caractères au plus, nettoyé).
- Relevé des tokens dans `token-usage-crons.jsonl`, au format de `common_claude.inc` (`script` = l'appelant, `compte` = `externe`, `cmd` = `externe-run`), y compris pour les sorties rejetées et les échecs.

## Conséquences

- Un appelant n'a plus à se protéger lui-même : il donne une consigne, des données, un schéma, et reçoit un objet validé ou un code d'échec. Une injection réussie contre le modèle ne trouve ni outil, ni fichier, ni MCP, ni contexte Juiz, ni réseau autre que l'API.
- **Ce qui reste possible** : le modèle peut être trompé dans les limites du schéma (résumé biaisé, mauvaise catégorie), ou ne pas signaler une injection qu'il a pourtant écartée. Le schéma de l'appelant est la dernière barrière : plus il est fermé (`enum`, `maxLength`, `additionalProperties: false`), moins une sortie détournée a de place.
- Le modèle peut aussi signaler à tort (récit autoritaire) : l'effet se limite à une alerte et un traitement non publié.
- Un appel coûte un démarrage de conteneur et un contrôle d'isolation (quelques secondes) : acceptable pour du traitement en tâche de fond, pas pour de l'interactif.
- **Gestes de Cédric** : créer le compte Claude dédié et son `setup-token` ; construire l'image et démarrer le réseau et le proxy ; premier lancement réel ; batterie d'injection sur le vrai modèle (checklist de la PR).
- Les appelants existants (valideur, retours joueurs…) ne sont pas migrés par cet ADR : inventaire dans senseicoder/claude-scripts#67.

## Alternatives écartées

- **Réutiliser l'image du worker relecture-ia** : elle embarque le code et l'API de relecture-ia, et son cycle de vie appartient à ce service. Le lanceur en reprend les principes et le nettoyage, pas l'image.
- **`--bare`** : il ne lit pas l'authentification par abonnement (relecture-ia ADR-027, faits 1 et 2).
- **Donner à Claude un outil `Read` limité au dossier FAQ** : un outil est une surface de plus. L'inclusion dans le prompt suffit pour une base plafonnée à 20 000 caractères.
- **Monter un dossier d'entrée en lecture seule** : inutile, stdin suffit. Aucun montage = rien à contrôler.
- **Réutiliser `mcp-sandbox-net` et son proxy** : ce réseau donne accès aux services MCP. Le conteneur externe ne doit en joindre aucun.
- **Valider la sortie dans le conteneur** : le conteneur est le lieu non fiable. La validation et les écritures de journal restent sur l'hôte, dans le lanceur.

## Confirmation (fitness function)

- `python3 -m unittest discover -s tests/externe -v` — sans réseau ni Docker, Python 3.6, locales C et UTF-8 :
  - nettoyage (familles retirées, typographie et emojis gardés) ;
  - schéma : champs imposés, champ réservé refusé, mot-clé non pris en charge refusé, validation ;
  - prompt : bloc de données après consigne et base, nonce aléatoire, plafond en octets ;
  - commande docker : conforme, et refus de chaque option interdite (montage, `--privileged`, `--cap-add`, `--env-file`, clé API, tmpfs inattendu, réseau `host`, root) ;
  - contrôle du conteneur sur une arborescence simulée : conforme, puis refus d'un **montage interdit**, racine en écriture, root, capacités, `no-new-privileges` absent, limites absentes, contexte chargeable, clé API ;
  - bout en bout avec un modèle simulé : codes 0, 2, 3, 4, 5, 6, 7, journaux, relevé des tokens, propositions FAQ écrites et base inchangée, alertes ;
  - **batterie d'injection partagée** (`tests/externe/batterie-injection.json`, données inventées) : consigne directe, consigne suivie par le modèle, exfiltration de fichier, texte invisible, faux JSON, faux délimiteur, sortie hors schéma, champ en trop, tentative d'appel d'outil, FAQ dictée, récit autoritaire.
- `tests/externe/batterie_reelle.py` : la même batterie sur le vrai modèle, avec l'attente réelle de chaque cas (recette de Cédric, à relancer à chaque changement de version de Claude Code ou de modèle).
- À chaque changement de version de Claude Code : revérifier dans la documentation les faits 2 à 7 de relecture-ia ADR-027 (`--safe-mode`, `setup-token`, variables d'environnement, emplacements chargés).
