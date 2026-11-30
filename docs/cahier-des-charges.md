# AeroSafe — Cahier des charges et conception

Projet fil rouge IPSA — Génie Logiciel et Développement Opérationnel. Version 1.0.

## 1. Contexte et objectifs

AeroSafe est une application web de **surveillance et d'analyse des données aéronautiques**. Elle s'appuie sur les données ouvertes de l'**OpenSky Network** (vecteurs d'état ADS-B) pour suivre des aéronefs, reconstruire leurs trajectoires et détecter des situations inhabituelles.

Objectifs :

1. rechercher et consulter les informations d'un aéronef ;
2. analyser ses observations et ses paramètres de vol ;
3. reconstruire et visualiser sa trajectoire sur une carte ;
4. détecter des comportements inhabituels (règles métier déterministes) ;
5. générer et enregistrer des alertes ;
6. proposer un dashboard de supervision ;
7. analyser les données aéronautiques et géospatiales ;
8. *(bonus)* comparer les règles à une approche d'apprentissage automatique.

## 2. Profils utilisateurs

| Profil | Description | Droits |
|---|---|---|
| **Utilisateur** | consulte et analyse les données | recherche, détail d'un aéronef, trajectoire/carte, statistiques, consultation des alertes |
| **Superviseur** | supervise aéronefs, règles et alertes | tout ce que fait l'Utilisateur + dashboard, modification des règles (seuil, activation), acquittement/réouverture des alertes, déclenchement des ingestions |

L'inscription publique crée toujours un Utilisateur ; les comptes Superviseur sont créés au démarrage (variables `SEED_*`).

## 3. Exigences

### 3.1 Fonctionnelles

| ID | Exigence | Profil |
|---|---|---|
| F1 | S'authentifier (JWT) et s'inscrire | tous |
| F2 | Rechercher un aéronef par ICAO24 ou indicatif ; voir sa dernière observation et son nombre d'alertes | U, S |
| F3 | Consulter les observations et paramètres de vol d'un aéronef | U, S |
| F4 | Afficher la trajectoire sur une carte avec les points d'alerte ; statistiques (durée, distance haversine, altitude min/moy/max, vitesse moy/max) | U, S |
| F5 | Évaluer les règles R1–R5 à chaque observation ingérée | système |
| F6 | Enregistrer les alertes (aéronef, règle, date, criticité, valeur, seuil, message) avec anti-spam 60 s | système |
| F7 | Lister/filtrer les alertes (aéronef, règle, criticité, statut) | U, S |
| F8 | Acquitter / rouvrir une alerte | S |
| F9 | Dashboard : totaux, par règle/criticité/statut, chronologie 5 min, top 5 aéronefs, 10 dernières alertes | S |
| F10 | Modifier seuil et activation des règles | S |
| F11 | Ingérer : API OpenSky (bbox), jeu de données historique, simulateur hors-ligne | S |
| F12 | Score d'anomalie par aéronef et comparaison règles/IA | U (score), S (comparaison) |

### 3.2 Non fonctionnelles

| ID | Exigence |
|---|---|
| NF1 | Sécurité : mots de passe hachés PBKDF2, JWT à expiration, rôles contrôlés côté serveur |
| NF2 | Performance : ingestion de 200 000 lignes en moins d'une minute (lots de 5 000, flush limité aux observations en alerte) |
| NF3 | Portabilité : PostgreSQL 16 en production, SQLite en développement et tests, déploiement Docker |
| NF4 | Qualité : ruff sans erreur, couverture de tests ≥ 85 %, CI automatisée |
| NF5 | Robustesse : une indisponibilité d'OpenSky renvoie une erreur 502 explicite, sans plantage |
| NF6 | Ergonomie : interface en français, thème sombre, responsive, accessible au clavier |
| NF7 | Observabilité : endpoint `/api/health`, healthchecks Docker |
| NF8 | Traçabilité des données : toute donnée simulée est étiquetée comme telle |

## 4. Règles métier

Une classe par règle dans `app/domain/regles.py` (sous-classes de `Regle`), évaluées par `MoteurRegles` (`app/domain/moteur.py`) à chaque observation ingérée, par rapport à l'observation précédente du même aéronef. Les seuils par défaut sont des constantes (`SEUIL_ALTITUDE`, `SEUIL_VITESSE`…) et les seuils effectifs sont lus dans la table `rules`.

| Règle | Condition de déclenchement | Seuil |
|---|---|---|
| R1 | `fetched_at − last_contact` > seuil | 60 s |
| R2 | `fetched_at − time_position` > seuil | 60 s |
| R3 | \|Δ altitude\| > seuil | 1 000 m |
| R4 | \|Δ vitesse\| > seuil | 50 m/s |
| R5 | Δ cap circulaire > seuil (350° → 20° = 30°) | 45° |

- R3–R5 : uniquement entre observations espacées de moins de 15 min (et non sur deux observations au sol).
- Criticité : `medium` si valeur ≥ seuil, `high` si ≥ 2×, `critical` si ≥ 3×.
- Anti-spam : au plus une alerte par aéronef et par règle sur 60 s.
- Message explicatif : valeur observée, valeur précédente, seuil.

## 5. Diagrammes UML

### 5.1 Cas d'utilisation

```mermaid
flowchart LR
    U([Utilisateur])
    S([Superviseur])
    O([OpenSky Network])

    subgraph AeroSafe
        UC1(S'authentifier / s'inscrire)
        UC2(Rechercher un aéronef)
        UC3(Consulter paramètres de vol)
        UC4(Visualiser la trajectoire)
        UC5(Consulter les statistiques et le score IA)
        UC6(Consulter les alertes)
        UC7(Consulter le dashboard)
        UC8(Modifier les règles)
        UC9(Acquitter / rouvrir une alerte)
        UC10(Déclencher une ingestion)
    end

    U --> UC1 & UC2 & UC3 & UC4 & UC5 & UC6
    S --> UC1 & UC2 & UC3 & UC4 & UC5 & UC6
    S --> UC7 & UC8 & UC9 & UC10
    UC10 --> O
```

*Le Superviseur hérite des cas d'utilisation de l'Utilisateur.*

### 5.2 Modèle de données (ER)

```mermaid
erDiagram
    USERS {
        int id PK
        string username UK
        string password_hash
        string role "utilisateur | superviseur"
    }
    AIRCRAFT {
        string icao24 PK
        string callsign
        string origin_country
        datetime first_seen
        datetime last_seen
    }
    OBSERVATIONS {
        int id PK
        string icao24 FK
        datetime fetched_at
        datetime time_position
        datetime last_contact
        float longitude
        float latitude
        float baro_altitude
        float velocity
        float heading
        float vertical_rate
        bool on_ground
    }
    RULES {
        string code PK "R1..R5"
        string name
        string description
        float threshold
        string unit
        bool enabled
    }
    ALERTS {
        int id PK
        string icao24 FK
        string rule_code FK
        string severity "medium | high | critical"
        datetime event_time
        datetime created_at
        float observed_value
        float threshold
        string message
        int observation_id FK
        string status "open | acknowledged"
    }
    AIRCRAFT ||--o{ OBSERVATIONS : "possède"
    AIRCRAFT ||--o{ ALERTS : "concerne"
    RULES ||--o{ ALERTS : "déclenche"
    OBSERVATIONS ||--o{ ALERTS : "provoque"
```

Index composite sur `observations (icao24, fetched_at)`.

### 5.3 Diagramme de classes (services)

```mermaid
classDiagram
    class ObservationData {
        +icao24
        +fetched_at
        +last_contact
        +time_position
        +baro_altitude
        +velocity
        +heading
    }
    class RuleConfig {
        +code
        +threshold
        +enabled
    }
    class RuleViolation {
        +rule_code
        +observed_value
        +threshold
        +severity
        +message
    }
    class RulesEngine {
        <<module>>
        +evaluate(current, previous, rules) RuleViolation[]
        +severity_for(observed, threshold)
        +heading_delta(a, b)
    }
    class Ingestor {
        +add(ObservationData) Alert[]
        -_previous cache
        -_last_alert cache
    }
    class AnomalyDetector {
        <<module>>
        +features(current, previous)
        +fit(rows) FittedModel
        +score(model, row) float
    }
    Ingestor --> RulesEngine : utilise
    RulesEngine ..> ObservationData
    RulesEngine ..> RuleConfig
    RulesEngine ..> RuleViolation
    AnomalyDetector ..> ObservationData
```

### 5.4 Séquence d'ingestion

```mermaid
sequenceDiagram
    actor S as Superviseur
    participant UI as Interface web
    participant API as API FastAPI
    participant OS as OpenSky / jeu de données / simulateur
    participant ING as Ingestor
    participant RE as Moteur de règles
    participant DB as PostgreSQL

    S->>UI: clic « Ingérer »
    UI->>API: POST /api/ingest/... (JWT)
    API->>API: vérifie le rôle Superviseur
    API->>OS: récupère les vecteurs d'état
    OS-->>API: observations
    API->>ING: ingest_batch(observations)
    loop chaque observation (ordre chronologique)
        ING->>DB: upsert aircraft, insert observation
        ING->>RE: evaluate(courante, précédente, règles)
        RE-->>ING: violations R1..R5
        ING->>ING: anti-spam 60 s, criticité
        ING->>DB: insert alerts
    end
    ING-->>API: bilan (observations, alertes par règle)
    API-->>UI: 200 JSON
    UI->>API: GET /api/dashboard/summary
    API-->>UI: KPI et graphiques
```

### 5.5 Architecture

```mermaid
flowchart TB
    subgraph Client
        SPA["SPA vanilla JS<br/>Leaflet · Chart.js"]
    end
    subgraph "Conteneur web (FastAPI / uvicorn)"
        AUTH[Authentification JWT]
        ROUT["Routeurs /api<br/>aircraft · alerts · rules · dashboard · ingest"]
        RULES[Moteur de règles R1-R5]
        AI["Module IA<br/>médiane / MAD"]
        ING[Pipeline d'ingestion]
    end
    DB[("PostgreSQL 16")]
    OS[["OpenSky Network<br/>API REST + jeux de données"]]

    SPA -->|HTTPS + Bearer| AUTH --> ROUT
    ROUT --> ING --> RULES
    ROUT --> AI
    ING --> DB
    ROUT --> DB
    ING -->|httpx| OS
```

## 6. Choix technologiques

| Besoin | Choix | Justification |
|---|---|---|
| API | FastAPI | imposé par la fiche ; validation Pydantic, OpenAPI automatique (`/docs`) |
| Persistance | SQLAlchemy 2 + PostgreSQL 16 | imposé ; SQLite en dev/tests grâce à `DATABASE_URL` |
| Authentification | PyJWT + PBKDF2 (stdlib) | pas de dépendance cryptographique supplémentaire |
| Front | HTML/CSS/JS vanilla | simplicité, aucun build ; servi par FastAPI |
| Carte / graphiques | Leaflet, Chart.js (npm, embarqués) | pas de CDN, fonctionne hors-ligne (hors tuiles) |
| Données | OpenSky REST + échantillons S3 publics | accès libre, sans compte |
| Tests / qualité | pytest, pytest-cov, ruff, Playwright | couverture, lint, vérification UI de bout en bout |
| DevOps | Docker, docker-compose, GitHub Actions, GHCR | cycle complet build → test → image |

## 7. Plan de tests

| Niveau | Contenu | Fichier |
|---|---|---|
| Unitaire — règles | franchissement du seuil, absence d'anomalie, cap circulaire (350→20), règle désactivée, observations non consécutives, criticité, valeurs manquantes, seuil personnalisé | `tests/test_regles.py` |
| Unitaire — services | hachage, simulateur déterministe, scores d'anomalie | `tests/test_services.py` |
| Intégration (TestClient, SQLite temporaire) | authentification requise, 401/403 par rôle, inscription, parcours simuler → rechercher → trajectoire → alertes → acquittement → dashboard, changement de seuil, anti-spam, endpoints IA, OpenSky (succès, 429, 500, JSON invalide, réseau coupé), chargement de dataset | `tests/test_api.py` |
| Bout en bout | captures Playwright de chaque onglet, absence d'erreur console JS, masquage des onglets Superviseur | `scripts/ui_check.py` |
| CI | ruff, pytest ≥ 85 %, build Docker, test de fumée `/api/health` | `.github/workflows/ci.yml` |

## 8. Évolution IA

Le détecteur actuel est un **modèle statistique non supervisé** (`app/services/anomaly.py`) : caractéristiques entre observations consécutives (|Δ altitude|, |Δ vitesse|, Δ cap, âge du contact, âge de la position), médiane et MAD ajustées sur l'historique, score = `z/(z+3,5)` du plus grand z-score robuste, anomalie à partir de 0,5. Le dashboard classe chaque observation en *les deux / règles seules / IA seule / aucun*.

Pistes : remplacement direct par `sklearn.ensemble.IsolationForest` sur la même matrice de caractéristiques ; ajout de caractéristiques géospatiales (écart au couloir aérien habituel, densité de trafic) ; modèles de séquence (autoencodeur) sur les trajectoires entières ; étiquetage des alertes acquittées par les superviseurs pour passer à une évaluation supervisée (précision/rappel).

## 9. Limites connues

- Les tuiles de carte requièrent internet (OpenStreetMap).
- Quotas de l'API OpenSky anonyme ; la plupart des alertes R1/R2 sur les données live reflètent la latence de réception ADS-B plutôt qu'un incident réel.
- R1/R2 sur les extraits historiques s'appuient sur `lastcontact`/`lastposupdate` du snapshot.
- Pas de limitation de débit ni de rotation des jetons ; jeton stocké en `localStorage`.
- Le jeu de données téléchargé est un extrait tronqué d'une heure d'échantillon OpenSky (27/06/2022, 12 h UTC).
- Les alertes générées par le simulateur sont synthétiques et ne représentent pas de vrais incidents.
