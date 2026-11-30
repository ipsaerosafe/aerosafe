# AeroSafe ✈

Application web intelligente de **surveillance et d'analyse des données aéronautiques** issues de l'[OpenSky Network](https://opensky-network.org) — projet fil rouge IPSA (Génie Logiciel & Développement Opérationnel).

Rechercher un aéronef, consulter ses paramètres de vol, reconstruire et afficher sa trajectoire sur une carte, détecter des comportements inhabituels (règles métier R1–R5 + détecteur d'anomalies statistique), générer et enregistrer des alertes, superviser le tout depuis un dashboard.

Stack : Python 3.12 · FastAPI · SQLAlchemy 2 · PostgreSQL 16 (SQLite en dev/tests) · JWT (PyJWT) + PBKDF2 · front vanilla JS · Leaflet · Chart.js (embarqués localement) · CesiumJS (globe 3D, via CDN) · pytest · ruff · Docker · GitHub Actions.

## Démarrage rapide (Docker)

```bash
cp .env.example .env        # optionnel : change SECRET_KEY et les mots de passe
docker compose up --build   # PostgreSQL 16 + web
```

Ouvrir <http://localhost:8000> (API interactive : <http://localhost:8000/docs>, santé : `/api/health`).

| Compte | Mot de passe | Rôle |
|---|---|---|
| `supervisor` | `supervisor123` | Superviseur |
| `user` | `user123` | Utilisateur |

Comptes surchargeables via `SEED_*` (voir `.env.example`). L'inscription publique crée **toujours** un Utilisateur.

Premier usage : connectez-vous en superviseur → onglet **Dashboard** → **Simuler du trafic** (fonctionne hors-ligne), puis retournez sur **Carte & recherche**.

## Démonstration en 10 minutes

Parcours conseillé pour le livrable 2 (fonctionne hors-ligne grâce au simulateur).

| Temps | Profil | Action | Ce que l'on montre |
|---|---|---|---|
| 0:00 | — | page de connexion, puis `/docs` | authentification, API FastAPI documentée |
| 1:00 | Superviseur | Dashboard → **Simuler du trafic** | ingestion → moteur de règles → alertes enregistrées |
| 2:30 | Superviseur | Dashboard | KPI, alertes par règle R1–R5 et par criticité, chronologie, top 5 |
| 4:00 | Superviseur | Carte & recherche → avion avec le plus d'alertes | trajectoire sur la carte (points d'alerte en rouge), altitude, vitesse, cap, statistiques |
| 5:30 | Superviseur | Alertes → filtrer par règle, **Acquitter** puis **Rouvrir** | contenu d'une alerte : aéronef, règle, date, criticité, valeur, seuil, message |
| 6:30 | Superviseur | Règles → baisser le seuil de R3, simuler à nouveau | seuils paramétrables, plus d'alertes R3 |
| 7:30 | Superviseur | Dashboard → comparaison règles / IA | module IA (bonus) : score d'anomalie |
| 8:30 | Utilisateur | se reconnecter en `user` | onglets Superviseur masqués, acquittement refusé (403) |
| 9:15 | — | GitHub : PR, Actions, tag `v2.0` | branches, revue, CI/CD, versions |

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

## Mode développement

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
./scripts/vendor_assets.sh            # Leaflet + Chart.js via npm (déjà versionnés dans app/static/vendor)
uvicorn app.main:app --reload         # SQLite par défaut : sqlite:///./aerosafe.db
```

Pour utiliser PostgreSQL en local : `DATABASE_URL=postgresql+psycopg://aerosafe:aerosafe@localhost:5432/aerosafe`.

Qualité :

```bash
ruff check .          # lint (PEP 8, imports, bugs courants)
black --check .       # formatage PEP 8, lignes de 79 caractères
pytest --cov=app --cov-report=term-missing
python scripts/ui_check.py http://localhost:8000 screenshots   # Playwright : captures de chaque onglet + erreurs console JS
```

## Charger des données

Trois sources, toutes passant par le **même pipeline d'ingestion** (insertion + évaluation des règles + alertes).

### 1. API REST OpenSky (temps réel)

Dashboard → **Ingérer OpenSky (France)** ou `POST /api/ingest/opensky` (bbox par défaut : France métropolitaine, personnalisable). Identifiants optionnels : `OPENSKY_USER`/`OPENSKY_PASSWORD` (ou `OPENSKY_CLIENT_ID`/`OPENSKY_CLIENT_SECRET` pour l'OAuth2 actuel). Sans réseau, l'API répond une erreur **502 claire** (pas de plantage). Ingestion automatique en arrière-plan : `AUTO_INGEST=1` (toutes les 60 s).

### 2. Jeu de données historique OpenSky (téléchargement réel)

Les échantillons publics « state vectors » d'OpenSky sont téléchargeables sans compte sur `https://s3.opensky-network.org/data-samples/states/<date>/<heure>/states_<date>-<heure>.csv.tar` (catalogue : <https://opensky-network.org/data/datasets>). Une heure complète pèse ~140 Mo ; le script n'en télécharge qu'une partie.

```bash
python scripts/download_dataset.py --date 2022-06-27 --hour 12 --max-mb 20   # -> data/opensky_states_sample.csv.gz
python scripts/load_dataset.py --max-rows 200000                             # streaming par lots de 5 000 lignes
# ou : Dashboard -> « Charger le jeu de données » / POST /api/ingest/dataset {"max_rows": 200000}
# dans Docker : docker compose exec web python scripts/load_dataset.py --max-rows 200000
```

`fetched_at` = instant du snapshot de chaque ligne (`time`). Résultat vérifié lors du développement : 200 000 lignes réelles → 6 909 aéronefs, 3 677 alertes (R1, R2, R3, R4, R5), chargées en ≈ 27 s sur SQLite.

> Le fichier téléchargé est un **extrait tronqué** (début de l'heure 12 UTC du 27/06/2022), de la vraie donnée OpenSky : ses instants datent de 2022, donc les graphiques de chronologie du dashboard sont étalés dans le temps.

### 3. Replis si aucun téléchargement n'est possible

- `python scripts/poll_opensky.py --minutes 10 --interval 15` : interroge l'API live toutes les 15 s pour construire un historique local ;
- simulateur intégré (`POST /api/ingest/simulate`) : trafic **synthétique** avec anomalies injectées. Ces données sont toujours étiquetées `source: "simulation"` et ne sont jamais présentées comme provenant d'OpenSky.

## Carte 2D, globe 3D et photos

L'onglet **Carte & recherche** s'ouvre sur le **globe 3D** (vue par défaut) ; un sélecteur en haut à droite permet de passer à la **carte 2D**.

- **Globe 3D** : CesiumJS, imagerie satellite et relief Cesium ion. Les avions sont des **modèles 3D** (glTF, `app/static/models/cesium-air.glb`) orientés selon leur cap et placés à leur altitude ; contour blanc = sélectionné, rouge = alerte. La trajectoire sélectionnée est tracée en 3D avec les points d'alerte. Navigation : glisser = se déplacer, molette ou clic droit = zoom, Ctrl + glisser ou clic molette = incliner. Cesium est chargé depuis `cesium.com` (connexion requise) ; en cas d'échec la carte 2D reste utilisable.
- **Carte 2D** : Leaflet, embarqué localement (hors fond OpenStreetMap, fonctionne hors-ligne).

```bash
CESIUM_ION_TOKEN=...     # jeton gratuit : https://cesium.com/ion/tokens (sans jeton : fond OpenStreetMap, sans relief)
PHOTO_API_CONTACT=...    # ajouté au User-Agent des requêtes Planespotters
```

Le jeton Cesium est un jeton navigateur public, servi par `GET /api/config`.

**Trafic en direct** : la carte se rafraîchit toute les 10 s ; `AUTO_INGEST=1` (et `AUTO_INGEST_INTERVAL`) fait ingérer OpenSky en arrière-plan côté serveur. Les avions sont colorés par altitude (jaune bas → violet haut), rouge = alerte. Les modèles 3D s'affichent pour l'avion sélectionné ou sous ~450 km d'altitude de caméra.

**Photos d'avions** : à la sélection d'un aéronef, `GET /api/aircraft/{icao24}/photo` interroge l'API publique [Planespotters](https://www.planespotters.net/photo/api) (sans clé, résultat mis en cache) et le panneau de détail affiche la photo avec son crédit. Les avions simulés ont des codes ICAO24 fictifs : seuls les vrais avions (OpenSky) ont une photo.

Le modèle d'avion est l'exemple « Cesium Air » de CesiumJS (Apache-2.0 pour CesiumJS ; vérifier la licence du modèle avant diffusion).

**Logo** : `app/static/img/logo.svg` (aussi utilisé comme favicon).

## Exigences → fonctionnalités

| Exigence de la fiche projet | Réalisation |
|---|---|
| Rechercher et consulter un aéronef | `GET /api/aircraft?q=` (ICAO24 ou indicatif), onglet « Carte & recherche » |
| Analyser observations et paramètres de vol | `GET /api/aircraft/{icao24}/observations`, panneau détail (altitude, vitesse, cap, vitesse verticale) |
| Reconstruire et visualiser la trajectoire | `GET /api/aircraft/{icao24}/trajectory` (points + stats), polyligne Leaflet, points d'alerte en rouge |
| Détecter des comportements inhabituels | `app/domain/regles.py` (R1–R5) + `app/domain/moteur.py` + `app/services/anomaly.py` (IA) |
| Générer et enregistrer des alertes | table `alerts`, anti-spam 60 s, criticité medium/high/critical, message explicatif |
| Dashboard de supervision | `GET /api/dashboard/summary`, onglet Dashboard (KPI, barres par règle, chronologie 5 min, top 5, dernières alertes) |
| Analyse de données aéronautiques et géospatiales | distance haversine, stats altitude/vitesse, carte |
| Évolution IA (bonus) | détecteur statistique médiane/MAD, `GET /api/dashboard/ai-comparison` (règles vs IA) |
| Profils Utilisateur / Superviseur | JWT + contrôle de rôle côté serveur (401/403) |
| PostgreSQL, FastAPI, authentification | `docker-compose.yml`, `app/`, `app/security.py` |
| Tests, CI/CD, Docker, Git | `tests/`, `.github/workflows/ci.yml`, `Dockerfile`, branches + tags |

## Règles métier

| Règle | Détection | Seuil par défaut |
|---|---|---|
| R1 | `fetched_at − last_contact` > seuil (délai depuis le dernier contact) | 60 s |
| R2 | `fetched_at − time_position` > seuil (position trop ancienne) | 60 s |
| R3 | \|Δ altitude\| entre deux observations consécutives > seuil | 1 000 m |
| R4 | \|Δ vitesse\| entre deux observations consécutives > seuil | 50 m/s |
| R5 | changement de cap circulaire > seuil (350° → 20° = 30°, pas 330°) | 45° |

R3–R5 ne comparent que des observations espacées de **moins de 15 min** (et ignorent les aéronefs au sol pour les deux observations). Criticité : `medium` ≥ seuil, `high` ≥ 2× seuil, `critical` ≥ 3× seuil. Anti-spam : au plus une alerte par aéronef et par règle toutes les 60 s. Seuils modifiables et règles désactivables par un superviseur (onglet **Règles**).

## IA (bonus)

`app/services/anomaly.py` : détecteur non supervisé sans dépendance ML lourde. Caractéristiques entre observations consécutives : \|Δ altitude\|, \|Δ vitesse\|, Δ cap, âge du contact, âge de la position. Statistiques robustes (médiane / MAD) ajustées sur l'historique ; score ∈ [0, 1] issu du plus grand z-score robuste (`z / (z + 3,5)`), anomalie si score ≥ 0,5. Le dashboard compare règles et IA : *les deux / règles seules / IA seule / aucun*. **`sklearn.ensemble.IsolationForest` est un remplaçant direct** : l'entraîner sur `feature_matrix(...)` et normaliser `-score_samples` dans [0, 1].

## Structure du dépôt

```
app/
  main.py            application FastAPI, seed, ingestion auto
  config.py          paramètres (variables d'environnement)
  database.py        moteur et sessions SQLAlchemy
  models.py          users, aircraft, observations, rules, alerts
  security.py        PBKDF2 + JWT
  deps.py            utilisateur courant, contrôle de rôle
  routers/           auth, aircraft, alerts, rules, dashboard, ingest
  domain/            Aeronef, Alerte, Regle (R1–R5), MoteurRegles, ServiceAlertes,
                     interface DepotAlertes — sans base ni API
  repositories/      DepotAlertesSql (implémentation SQLAlchemy)
  services/          ingest, opensky, dataset, simulator, anomaly
  static/            index.html, css/, js/, vendor/ (Leaflet, Chart.js)
scripts/             download_dataset, load_dataset, poll_opensky, vendor_assets.sh, ui_check
tests/               unitaires (domaine, règles, alertes) + intégration (TestClient)
docs/                cahier-des-charges.md
.github/workflows/   ci.yml
Dockerfile · docker-compose{,.dev,.prod}.yml · .env.example · ruff.toml · pyproject.toml
CHANGELOG.md
```

## Conception et conventions de code

- **Domaine sans dépendance technique** (`app/domain/`) : `Aeronef`, `Alerte`, `Regle` et ses sous-classes, `MoteurRegles`, `ServiceAlertes`, interface `DepotAlertes`. Nommé en français, comme la fiche projet ; l'infrastructure (API, base, services) est en anglais.
- **Encapsulation** : attributs privés, modification par des méthodes qui valident (`Alerte(seuil=0)` ou `regle.seuil = -5` lèvent `ValueError`).
- **Héritage et polymorphisme** : `Regle` (abstraite) → `RegleAnciennete` (R1, R2) / `RegleVariation` (R3, R4, R5). Le moteur appelle `evaluer()` sans connaître la règle.
- **SOLID** : une règle R6 = une nouvelle classe, sans modifier le moteur ; `ServiceAlertes` dépend de l'abstraction `DepotAlertes`, l'implémentation SQL est injectée. Diagrammes de classes, séquence et composants : [docs/cahier-des-charges.md](docs/cahier-des-charges.md#5-diagrammes-uml).
- **PEP 8 / PEP 257** : Black (79 caractères), Ruff (pycodestyle, nommage, docstrings Google avec `Args`/`Returns`, annotations de type), vérifiés en CI.
- **Seuils paramétrables** : constantes par défaut (`SEUIL_ALTITUDE`…), valeurs effectives en base et modifiables par un superviseur.

## Workflow Git

- `main` : code stable et livrable (publie l'image Docker) ; `develop` : intégration.
- Une branche par sujet (`feature/*`, `docs/*`, `chore/*`), fusionnée dans `develop` par **pull request** après CI verte et relecture ; `develop` est fusionné dans `main` à chaque version.
- Commits conventionnels (`feat:`, `fix:`, `refactor:`, `build:`, `docs:`, `test:`…), un changement logique par commit.
- Tags : `v0.1` (API + règles) · `v0.2` (interface) · `v0.3` (Docker / CI) · `v1.0` (IA + documentation) · `v2.0` (refonte objet, PEP 8 / 257, environnements Docker). Détail dans [CHANGELOG.md](CHANGELOG.md).

## CI/CD (GitHub Actions)

`ruff check` → `black --check` → `pytest --cov` (seuil 85 %) → validation des fichiers compose dev/prod → build des images `dev` et `prod` → test de fumée sur `/api/health` → publication de l'image sur GHCR (`ghcr.io/<owner>/<repo>`) sur `main`.

## Checklist sécurité

- [x] Mots de passe hachés PBKDF2-SHA256 (390 000 itérations, sel aléatoire), comparaison à temps constant
- [x] JWT signé HS256 avec expiration ; contrôle des rôles **côté serveur** (401 sans jeton, 403 sans le bon rôle)
- [x] Inscription publique limitée au rôle Utilisateur (le champ `role` envoyé est ignoré)
- [x] Requêtes SQL paramétrées via SQLAlchemy ; sorties HTML échappées côté front
- [x] Conteneur exécuté par un utilisateur non-root, healthcheck, secrets via variables d'environnement
- [x] `POST /api/ingest/dataset` ne lit que des fichiers du dossier `data/` (nom de fichier, pas de chemin libre)
- [x] En production, un avertissement est journalisé au démarrage si `SECRET_KEY` ou le mot de passe superviseur de démonstration n'ont pas été changés
- [ ] **À faire avant production** : changer `SECRET_KEY` et les comptes de démonstration, servir derrière HTTPS, ajouter une limitation de débit sur `/auth/login`, envisager un jeton en cookie `HttpOnly` plutôt que `localStorage`

## Limites connues

- Les tuiles de la carte viennent d'OpenStreetMap : sans internet, la carte est vide (les marqueurs et trajectoires restent calculés).
- L'API OpenSky anonyme est limitée en quotas ; sans identifiants, les erreurs 429 sont possibles.
- Le détecteur IA est statistique (non supervisé), sans étiquettes de vérité terrain.
