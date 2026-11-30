# Journal des versions

Format inspiré de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/), versions selon [SemVer](https://semver.org/lang/fr/).

## [2.0.1] — 2026-11-30

### Ajouté
- Scénario de démonstration en 10 minutes dans le README (livrable 2).

### Supprimé
- `Alerte.acquitter()` et `Alerte.statut` du domaine : jamais utilisés par l'application, et contraires à l'interface qui permet de rouvrir une alerte.
- Constantes `SEVERITIES` et `STATUSES` de `app/models.py`, doublons des énumérations `Criticite` et `StatutAlerte`.

### Corrigé
- L'acquittement d'une alerte passe par `Alert.change_status()`, qui refuse un statut inconnu (`ValueError`), au lieu d'une affectation directe dans la route.

## [2.0.0] — 2026-11-30

Refonte orientée objet du moteur de règles et mise aux normes PEP 8 / PEP 257.

### Ajouté
- Paquet `app/domain/` sans dépendance à la base ni à l'API :
  - `Aeronef` et `Alerte` avec validation (`ValueError`) et `__str__` (#2) ;
  - classe abstraite `Regle`, sous-classes R1 à R5, `MoteurRegles` (#3) ;
  - interface `DepotAlertes`, `ServiceAlertes` (anti-spam), `DepotAlertesSql` (#4).
- Les observations dont l'adresse ICAO24 est invalide sont comptées dans `rejected` au lieu de faire échouer le lot (#2).
- Environnements Docker séparés : `Dockerfile` multi-étapes (`dev`, `prod`), `docker-compose.dev.yml`, `docker-compose.prod.yml` avec secrets obligatoires (#6).
- Diagrammes UML de classes, séquence et composants mis à jour, tableau SOLID, ce journal.

### Modifié
- Black remplace `ruff format` ; lignes de 79 caractères (#1).
- Ruff vérifie les docstrings (convention Google), les annotations de type et le nommage PEP 8 (#5).
- `scripts/ui_check.py` découpé en fonctions, sans variables globales (#5).
- La CI construit les images `dev` et `prod` et valide les fichiers compose (#6).

### Supprimé
- `app/services/rules_engine.py`, remplacé par `app/domain/regles.py` et `app/domain/moteur.py` (#3).

### Corrigé
- `str()` d'une règle en degrés affichait « 45 ° » au lieu de « 45° » (#3).

## [1.0.0] — 2026-11-03

### Ajouté
- Détecteur d'anomalies statistique (médiane / MAD) et comparaison règles / IA dans le dashboard.
- Cahier des charges avec diagrammes UML (Mermaid), README.

## [0.3.0] — 2026-11-03

### Ajouté
- `Dockerfile`, `docker-compose.yml` avec PostgreSQL 16, pipeline GitHub Actions.
- Téléchargement et chargement du jeu de données OpenSky, interrogation périodique de l'API.

## [0.2.0] — 2026-11-03

### Ajouté
- Interface web : carte Leaflet, dashboard Chart.js, onglets alertes et règles.

## [0.1.0] — 2026-11-03

### Ajouté
- API FastAPI, authentification JWT avec rôles Utilisateur / Superviseur, ingestion OpenSky, règles R1 à R5 et alertes.

[2.0.1]: https://github.com/ipsaerosafe/aerosafe/compare/v2.0...v2.0.1
[2.0.0]: https://github.com/ipsaerosafe/aerosafe/compare/v1.0...v2.0
[1.0.0]: https://github.com/ipsaerosafe/aerosafe/compare/v0.3...v1.0
[0.3.0]: https://github.com/ipsaerosafe/aerosafe/compare/v0.2...v0.3
[0.2.0]: https://github.com/ipsaerosafe/aerosafe/compare/v0.1...v0.2
[0.1.0]: https://github.com/ipsaerosafe/aerosafe/releases/tag/v0.1
