# Guide technique

Compléments au [README](../README.md) : environnements Docker, chargement des données, carte et globe, correspondance avec la fiche projet, conventions de code et sécurité. Les règles métier, le module IA et les limites connues sont décrits dans le [cahier des charges](cahier-des-charges.md).

## Environnements Docker

Le `Dockerfile` a trois étapes : `base` (dépendances), `dev` et `prod`. `docker-compose.yml` décrit les services communs ; un fichier de surcharge choisit l'environnement.

| | Développement | Production |
|---|---|---|
| Commande | `docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build` | `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build` |
| Image | `dev` : + pytest, ruff, black | `prod` : code copié, utilisateur non-root, healthcheck |
| Code | dépôt monté dans le conteneur, `uvicorn --reload` | figé dans l'image |
| PostgreSQL | publié sur l'hôte (`DB_PORT`, 5432) | interne au réseau Docker |
| Secrets | valeurs de démonstration acceptées | `SECRET_KEY`, `POSTGRES_PASSWORD`, `SEED_*_PASSWORD` **obligatoires** (démarrage refusé sinon) |
| Ingestion OpenSky auto | désactivée | activée (`AUTO_INGEST=1`) |

Tests dans le conteneur de dev : `docker compose -f docker-compose.yml -f docker-compose.dev.yml exec web pytest`.

`docker compose up` seul reste la démo rapide (image `prod`, secrets de démonstration, avertissement au démarrage).

## Charger des données

Les trois sources passent par le **même pipeline d'ingestion** (insertion, évaluation des règles, alertes).

### API REST OpenSky (temps réel)

Dashboard → **Ingérer OpenSky (France)** ou `POST /api/ingest/opensky` (bbox par défaut : France métropolitaine, personnalisable). Identifiants optionnels : `OPENSKY_USER`/`OPENSKY_PASSWORD` (ou `OPENSKY_CLIENT_ID`/`OPENSKY_CLIENT_SECRET` pour l'OAuth2). Sans réseau, l'API renvoie une erreur **502** claire. Ingestion automatique en arrière-plan : `AUTO_INGEST=1` (toutes les 60 s).

### Jeu de données historique OpenSky

Les échantillons publics « state vectors » sont téléchargeables sans compte sur `https://s3.opensky-network.org/data-samples/states/<date>/<heure>/states_<date>-<heure>.csv.tar` (catalogue : <https://opensky-network.org/data/datasets>). Une heure complète pèse environ 140 Mo ; le script n'en télécharge qu'une partie.

```bash
python scripts/download_dataset.py --date 2022-06-27 --hour 12 --max-mb 20   # -> data/opensky_states_sample.csv.gz
python scripts/load_dataset.py --max-rows 200000                             # streaming par lots de 5 000 lignes
# ou : Dashboard -> « Charger le jeu de données » / POST /api/ingest/dataset {"max_rows": 200000}
# dans Docker : docker compose exec web python scripts/load_dataset.py --max-rows 200000
```

`fetched_at` correspond à l'instant du snapshot de chaque ligne (`time`). Résultat mesuré : 200 000 lignes réelles, 6 909 aéronefs, 3 677 alertes (R1 à R5), chargées en 27 s environ sur SQLite. Les instants datent de 2022, donc la chronologie du dashboard est étalée dans le temps.

### Replis hors-ligne

- `python scripts/poll_opensky.py --minutes 10 --interval 15` : interroge l'API live toutes les 15 s pour construire un historique local.
- Simulateur (`POST /api/ingest/simulate`) : trafic **synthétique** avec anomalies injectées, toujours étiqueté `source: "simulation"`.

## Carte 2D, globe 3D et photos

- **Globe 3D** (vue par défaut) : CesiumJS, chargé depuis `cesium.com`. Modèles 3D glTF (`app/static/models/cesium-air.glb`) orientés selon le cap et placés à leur altitude ; contour blanc = sélectionné, rouge = alerte. Navigation : glisser = se déplacer, molette = zoom, Ctrl + glisser = incliner. En cas d'échec, la carte 2D reste utilisable.
- **Carte 2D** : Leaflet, embarqué localement (seul le fond OpenStreetMap demande internet).
- **Trafic en direct** : rafraîchissement toutes les 10 s, avions colorés par altitude (jaune bas, violet haut), rouge = alerte.
- **Photos** : `GET /api/aircraft/{icao24}/photo` interroge l'API publique [Planespotters](https://www.planespotters.net/photo/api) (sans clé, mise en cache). Les avions simulés n'ont pas de photo.

```bash
CESIUM_ION_TOKEN=...     # jeton gratuit : https://cesium.com/ion/tokens (sans jeton : fond OpenStreetMap, sans relief)
PHOTO_API_CONTACT=...    # ajouté au User-Agent des requêtes Planespotters
```

Le modèle d'avion est l'exemple « Cesium Air » de CesiumJS (Apache-2.0 pour CesiumJS ; vérifier la licence du modèle avant diffusion).

## Exigences → fonctionnalités

| Exigence de la fiche projet | Réalisation |
|---|---|
| Rechercher et consulter un aéronef | `GET /api/aircraft?q=` (ICAO24 ou indicatif), onglet « Carte & recherche » |
| Analyser observations et paramètres de vol | `GET /api/aircraft/{icao24}/observations`, panneau détail |
| Reconstruire et visualiser la trajectoire | `GET /api/aircraft/{icao24}/trajectory` (points + stats), points d'alerte en rouge |
| Détecter des comportements inhabituels | `app/domain/regles.py` (R1-R5), `app/domain/moteur.py`, `app/services/anomaly.py` (IA) |
| Générer et enregistrer des alertes | table `alerts`, anti-spam 60 s, criticité medium/high/critical, message explicatif |
| Dashboard de supervision | `GET /api/dashboard/summary`, onglet Dashboard |
| Analyse de données aéronautiques et géospatiales | distance haversine, stats altitude/vitesse, carte |
| Évolution IA (bonus) | détecteur médiane/MAD, `GET /api/dashboard/ai-comparison` |
| Profils Utilisateur / Superviseur | JWT + contrôle de rôle côté serveur (401/403) |
| PostgreSQL, FastAPI, authentification | `docker-compose.yml`, `app/`, `app/security.py` |
| Tests, CI/CD, Docker, Git | `tests/`, `.github/workflows/ci.yml`, `Dockerfile`, branches + tags |

## Conception et conventions de code

- **Domaine sans dépendance technique** (`app/domain/`) : `Aeronef`, `Alerte`, `Regle` et ses sous-classes, `MoteurRegles`, `ServiceAlertes`, interface `DepotAlertes`. Nommé en français comme la fiche projet ; l'infrastructure est en anglais.
- **Encapsulation** : attributs privés, modification par des méthodes qui valident (`Alerte(seuil=0)` ou `regle.seuil = -5` lèvent `ValueError`).
- **Héritage et polymorphisme** : `Regle` (abstraite) → `RegleAnciennete` (R1, R2) / `RegleVariation` (R3, R4, R5). Le moteur appelle `evaluer()` sans connaître la règle.
- **SOLID** : une règle R6 = une nouvelle classe, sans modifier le moteur ; `ServiceAlertes` dépend de l'abstraction `DepotAlertes`, l'implémentation SQL est injectée. Diagrammes : [cahier des charges](cahier-des-charges.md#5-diagrammes-uml).
- **PEP 8 / PEP 257** : Black (79 caractères), Ruff (pycodestyle, nommage, docstrings Google, annotations de type), vérifiés en CI.

## Checklist sécurité

- [x] Mots de passe hachés PBKDF2-SHA256 (390 000 itérations, sel aléatoire), comparaison à temps constant
- [x] JWT signé HS256 avec expiration ; contrôle des rôles **côté serveur** (401 sans jeton, 403 sans le bon rôle)
- [x] Inscription publique limitée au rôle Utilisateur (le champ `role` envoyé est ignoré)
- [x] Requêtes SQL paramétrées via SQLAlchemy ; sorties HTML échappées côté front
- [x] Conteneur non-root, healthcheck, secrets via variables d'environnement
- [x] `POST /api/ingest/dataset` ne lit que des fichiers du dossier `data/`
- [x] Avertissement au démarrage en production si `SECRET_KEY` ou le mot de passe superviseur de démonstration n'ont pas été changés
- [ ] **Avant production** : changer `SECRET_KEY` et les comptes de démonstration, servir en HTTPS, limiter le débit sur `/auth/login`, envisager un cookie `HttpOnly` plutôt que `localStorage`
