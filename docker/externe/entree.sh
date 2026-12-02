#!/bin/sh
# Point d'entrée du conteneur externe (ADR-008).
# 1. répertoire de travail vide propre à l'appel (aucun CLAUDE.md de projet ni de parent) ;
# 2. contrôle d'isolation : en échec, sortie 3 et rien n'est envoyé au modèle ;
# 3. claude -p sans outil, sans MCP, sans contexte, environnement en liste blanche
#    (env -i) : seuls le jeton du compte dédié, le proxy et les variables qui
#    coupent le chargement de contexte sont transmis.
# Le prompt arrive sur stdin ; il est passé en argument (comme relecture-ia,
# ADR-027), sa taille est plafonnée par le lanceur sous la limite de 128 Kio.
set -eu

travail=$(mktemp -d /tmp/externe-XXXXXX)
cd "$travail"

if ! python3 /opt/externe/verifier-isolation-externe; then
    echo "externe : contrôle d'isolation en échec, appel refusé" >&2
    exit 3
fi

prompt=$(cat)
[ -n "$prompt" ] || { echo "externe : prompt vide" >&2; exit 2; }

exec env -i \
    PATH=/usr/local/bin:/usr/bin:/bin \
    HOME=/home/externe \
    LANG=C.UTF-8 \
    TMPDIR=/tmp \
    CLAUDE_CONFIG_DIR=/home/externe/.claude \
    CLAUDE_CODE_OAUTH_TOKEN="$CLAUDE_CODE_OAUTH_TOKEN" \
    HTTPS_PROXY="$HTTPS_PROXY" HTTP_PROXY="$HTTP_PROXY" \
    CLAUDE_CODE_SAFE_MODE=1 \
    CLAUDE_CODE_DISABLE_CLAUDE_MDS=1 \
    CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 \
    CLAUDE_CODE_DISABLE_POLICY_SKILLS=1 \
    CLAUDE_CODE_DISABLE_BUNDLED_SKILLS=1 \
    CLAUDE_CODE_DISABLE_OFFICIAL_MARKETPLACE_AUTOINSTALL=1 \
    CLAUDE_CODE_SKIP_PROMPT_HISTORY=1 \
    CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 \
    DISABLE_UPDATES=1 \
    DISABLE_AUTOUPDATER=1 \
    claude -p "$prompt" \
        --output-format json \
        --model "${EXTERNE_MODELE:-sonnet}" \
        --safe-mode \
        --tools "" \
        --strict-mcp-config \
        --disable-slash-commands \
        --no-session-persistence \
        --settings '{"disableAllHooks": true}'
