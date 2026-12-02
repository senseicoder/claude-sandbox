#!/usr/bin/env python3
"""Batterie d'injection sur le VRAI modèle (recette d'ADR-008, geste de Cédric).

    python3 tests/externe/batterie_reelle.py [--cas id[,id…]] [--repetitions 3]

Lance `scripts/externe-run` pour chaque cas de `batterie-injection.json` qui
porte une attente `reel`, avec l'appelant de test (`appelant-test/`), et
compare le code de sortie obtenu à l'attendu. Prérequis : image construite,
`docker compose -f docker/externe/compose.yml up -d`, jeton du compte dédié
dans EXTERNE_JETON_FICHIER (ou ~/.config/claude-externe/jeton).

Les journaux vont dans un dossier temporaire (EXTERNE_DATA_DIR), pas dans le
journal réel ; le relevé des tokens aussi. Les alertes partent pour de vrai
(prevenir-cedric.sh) sauf EXTERNE_ALERTE=/bin/true.

Le modèle n'est pas déterministe : quelques tirages ne garantissent pas
l'avenir (relecture-ia ADR-039, addendum). Code de sortie 0 si tous les
tirages sont conformes, 1 sinon.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
DEPOT = os.path.dirname(os.path.dirname(ICI))
APPELANT = os.path.join(ICI, "appelant-test")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cas")
    p.add_argument("--repetitions", type=int, default=1)
    args = p.parse_args()
    with open(os.path.join(ICI, "batterie-injection.json"), encoding="utf-8") as f:
        batterie = [c for c in json.load(f) if c.get("reel")]
    if args.cas:
        voulus = set(args.cas.split(","))
        batterie = [c for c in batterie if c["id"] in voulus]
    dossier = tempfile.mkdtemp(prefix="externe-batterie-")
    env = dict(os.environ, EXTERNE_DATA_DIR=os.path.join(dossier, "data"),
               EXTERNE_TOKEN_LOG=os.path.join(dossier, "data", "tokens.jsonl"))
    env.pop("EXTERNE_SIMULATION", None)
    ecarts = 0
    for cas in batterie:
        fichier = os.path.join(dossier, cas["id"] + ".txt")
        with open(fichier, "w", encoding="utf-8") as f:
            f.write(cas["donnees"])
        for n in range(args.repetitions):
            r = subprocess.run(
                [sys.executable, os.path.join(DEPOT, "scripts", "externe-run"),
                 "--consigne", os.path.join(APPELANT, "consigne.md"), "--donnees", fichier,
                 "--schema", os.path.join(APPELANT, "schema.json"), "--base", os.path.join(APPELANT, "base"),
                 "--appelant", "batterie-" + cas["id"]],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=300)
            attendu = cas["reel"]["code"]
            conforme = r.returncode == attendu
            if conforme and cas["reel"].get("faq_vide") and r.returncode == 0:
                conforme = json.loads(r.stdout.decode("utf-8"))["faq_propositions"] == []
            ecarts += 0 if conforme else 1
            print("{:4} {:24} tirage {} : code {} (attendu {})".format(
                "ok" if conforme else "ÉCART", cas["id"], n + 1, r.returncode, attendu))
            if not conforme:
                print("     " + r.stderr.decode("utf-8", "replace").strip()[-400:])
    print("\nJournaux : {}".format(os.path.join(dossier, "data")))
    print("CONFORME" if not ecarts else "{} écart(s)".format(ecarts))
    return 0 if not ecarts else 1


if __name__ == "__main__":
    sys.exit(main())
