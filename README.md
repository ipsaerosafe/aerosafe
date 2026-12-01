# AeroSafe ✈

Application web de **surveillance et d'analyse des données aéronautiques** issues de l'[OpenSky Network](https://opensky-network.org). Projet fil rouge IPSA (Génie Logiciel & Développement Opérationnel).

Rechercher un aéronef, consulter ses paramètres de vol, afficher sa trajectoire sur une carte 2D ou un globe 3D, détecter des comportements inhabituels (règles R1 à R5 et détecteur d'anomalies statistique), enregistrer des alertes et superviser le tout depuis un dashboard.

**Stack** : Python 3.12, FastAPI, SQLAlchemy 2, PostgreSQL 16 (SQLite en dev), JWT, JavaScript natif, Leaflet, Chart.js, CesiumJS, pytest, Docker, GitHub Actions.

## Démarrage rapide

```bash
cp .env.example .env        # optionnel : change SECRET_KEY et les mots de passe
docker compose up --build
```

Ouvrir <http://localhost:8000> (API : `/docs`, santé : `/api/health`).

| Compte | Mot de passe | Rôle |
|---|---|---|
| `supervisor` | `supervisor123` | Superviseur |
| `user` | `user123` | Utilisateur |

Premier usage : se connecter en superviseur, onglet **Dashboard**, **Simuler du trafic** (fonctionne hors-ligne), puis **Carte & recherche**.

## Développement

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload         # SQLite par défaut

ruff check . && black --check .
pytest --cov=app
```

Environnements Docker dev et prod : voir le [guide technique](docs/guide-technique.md#environnements-docker).

## Données

Trois sources, toutes traitées par le même pipeline (ingestion, règles, alertes) :

- **OpenSky en direct** : bouton du Dashboard ou `POST /api/ingest/opensky`
- **Jeu de données historique OpenSky** : `scripts/download_dataset.py` puis `scripts/load_dataset.py`
- **Simulateur** : trafic synthétique avec anomalies injectées, utilisable hors-ligne

Détails : [guide technique](docs/guide-technique.md#charger-des-données).

## Structure

```
app/
  domain/        règles R1-R5, moteur, alertes (sans base ni API)
  routers/       auth, aircraft, alerts, rules, dashboard, ingest
  services/      ingestion, OpenSky, dataset, simulateur, IA
  repositories/  accès SQL
  static/        front (HTML, CSS, JS)
scripts/         téléchargement et chargement des données
tests/           tests unitaires et d'intégration
docs/            documentation
```

## Workflow Git et CI

- `main` : versions stables ; `develop` : intégration ; une branche par sujet, fusionnée par pull request.
- Commits conventionnels (`feat:`, `fix:`, `docs:`...). Historique des versions : [CHANGELOG.md](CHANGELOG.md).
- CI : ruff, black, pytest (couverture minimale 85 %), build des images Docker, publication sur GHCR depuis `main`.

## Documentation

- [Cahier des charges](docs/cahier-des-charges.md) : exigences, règles métier, diagrammes UML, IA, limites connues
- [Guide technique](docs/guide-technique.md) : Docker, données, carte et globe, conventions de code, sécurité
- [Démonstration en 10 minutes](docs/demo.md)
