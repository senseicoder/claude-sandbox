# Image du lanceur externe-run (ADR-008) — contexte de build : racine du dépôt.
#   docker build -f docker/externe/Dockerfile -t claude-sandbox/externe:latest .
#
# Contient seulement Python (pour le contrôle d'isolation) et Claude Code,
# installé depuis le dépôt apt officiel signé (même méthode que relecture-ia,
# ADR-027). Aucun CLAUDE.md, aucune politique managed (/etc/claude-code
# supprimé), aucun réglage, aucune skill, aucun MCP, aucun outil réseau
# (curl, gnupg purgés après installation). Lancée par scripts/externe-run :
# racine en lecture seule, aucune capacité, utilisateur non root, aucun
# montage de l'hôte, réseau interne claude-externe-net seulement.
FROM python:3.12-slim

ARG CLAUDE_CODE_CANAL=stable
# Empreinte publiée par la documentation officielle (page « setup », dépôt apt).
ARG CLAUDE_CODE_CLE=31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE

RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends ca-certificates curl gnupg; \
    install -d -m 0755 /etc/apt/keyrings; \
    curl -fsSL https://downloads.claude.ai/keys/claude-code.asc -o /etc/apt/keyrings/claude-code.asc; \
    gpg --show-keys --with-colons /etc/apt/keyrings/claude-code.asc | grep -q "^fpr:*:${CLAUDE_CODE_CLE}:"; \
    echo "deb [signed-by=/etc/apt/keyrings/claude-code.asc] https://downloads.claude.ai/claude-code/apt/${CLAUDE_CODE_CANAL} ${CLAUDE_CODE_CANAL} main" \
        > /etc/apt/sources.list.d/claude-code.list; \
    apt-get update; \
    apt-get install -y --no-install-recommends claude-code; \
    apt-get purge -y curl gnupg; \
    apt-get autoremove -y; \
    rm -rf /var/lib/apt/lists/* /etc/claude-code; \
    claude --version

COPY scripts/verifier-isolation-externe /opt/externe/verifier-isolation-externe
COPY docker/externe/entree.sh /opt/externe/entree.sh

# Utilisateur non root dédié (uid 10002, distinct de l'uid 1000 de la variante
# générale et de l'uid 10001 du worker relecture-ia). Son répertoire personnel
# est un tmpfs posé par le lanceur : rien n'y survit à l'appel.
RUN useradd --uid 10002 --no-create-home --home-dir /home/externe --shell /usr/sbin/nologin externe \
    && install -d -o externe -g externe -m 0700 /home/externe \
    && chmod 0555 /opt/externe/verifier-isolation-externe /opt/externe/entree.sh

USER externe
ENV HOME=/home/externe \
    CLAUDE_CONFIG_DIR=/home/externe/.claude \
    PYTHONDONTWRITEBYTECODE=1
WORKDIR /home/externe

ENTRYPOINT ["/opt/externe/entree.sh"]
