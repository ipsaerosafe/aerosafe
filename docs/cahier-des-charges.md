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
| NF4 | Qualité : PEP 8 (Black, 79 caractères), docstrings PEP 257 et annotations vérifiées par Ruff, couverture de tests ≥ 85 %, CI automatisée |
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

### 5.3 Diagramme de classes (domaine)

Le domaine (`app/domain/`) ne dépend ni de la base ni de l'API. Les règles forment une hiérarchie : `Regle` porte l'algorithme commun (`evaluer`), chaque sous-classe fournit sa mesure. `MoteurRegles` ne manipule que des `Regle` (polymorphisme) et `ServiceAlertes` ne connaît que l'interface `DepotAlertes` (inversion de dépendance).

```mermaid
classDiagram
    direction LR

    class ObservationData {
        <<dataclass>>
        +icao24: str
        +fetched_at: datetime
        +last_contact: datetime
        +time_position: datetime
        +baro_altitude: float
        +velocity: float
        +heading: float
        +on_ground: bool
    }

    class Aeronef {
        -_icao24: str
        -_indicatif: str
        -_pays_origine: str
        +icao24() str
        +changer_indicatif(indicatif)
        +changer_pays_origine(pays)
        +__str__() str
    }

    class Criticite {
        <<enumeration>>
        MOYENNE
        ELEVEE
        CRITIQUE
        +depuis_depassement(valeur, seuil)$ Criticite
    }

    class StatutAlerte {
        <<enumeration>>
        OUVERTE
        ACQUITTEE
    }

    class Alerte {
        -_icao24: str
        -_code_regle: str
        -_horodatage: datetime
        -_valeur_observee: float
        -_seuil: float
        -_message: str
        +criticite() Criticite
        +statut() StatutAlerte
        +acquitter()
        +__str__() str
    }

    class Regle {
        <<abstract>>
        +code: str
        +nom: str
        +unite: str
        +SEUIL_PAR_DEFAUT: float
        -_seuil: float
        +active: bool
        +seuil(valeur)
        +evaluer(courante, precedente) Alerte
        +mesurer(courante, precedente)* float
        +expliquer(courante, precedente, valeur)* str
    }

    class RegleAnciennete {
        <<abstract>>
        +CHAMP: str
        +mesurer(courante, precedente) float
    }

    class RegleVariation {
        <<abstract>>
        +CHAMP: str
        +ecart(avant, apres) float
        +mesurer(courante, precedente) float
        +expliquer(courante, precedente, valeur) str
    }

    class RegleDernierContact {
        +code = "R1"
    }
    class ReglePositionAncienne {
        +code = "R2"
    }
    class RegleVariationAltitude {
        +code = "R3"
    }
    class RegleVariationVitesse {
        +code = "R4"
    }
    class RegleChangementCap {
        +code = "R5"
        +ecart(avant, apres) float
    }

    class MoteurRegles {
        +regles: list~Regle~
        +evaluer(courante, precedente) list~Alerte~
    }

    class DepotAlertes {
        <<interface>>
        +date_derniere_alerte(icao24, code_regle)* datetime
        +enregistrer(alerte, observation_id)*
    }

    class DepotAlertesMemoire
    class DepotAlertesSql {
        -_dernieres: dict
    }

    class ServiceAlertes {
        +depot: DepotAlertes
        +delai_anti_spam: float
        +est_doublon(alerte) bool
        +traiter(alertes, observation_id) list~Alerte~
    }

    Regle <|-- RegleAnciennete
    Regle <|-- RegleVariation
    RegleAnciennete <|-- RegleDernierContact
    RegleAnciennete <|-- ReglePositionAncienne
    RegleVariation <|-- RegleVariationAltitude
    RegleVariation <|-- RegleVariationVitesse
    RegleVariation <|-- RegleChangementCap

    MoteurRegles o-- "1..*" Regle
    Regle ..> ObservationData : lit
    Regle ..> Alerte : crée
    Alerte --> Criticite
    Alerte --> StatutAlerte

    DepotAlertes <|.. DepotAlertesMemoire
    DepotAlertes <|.. DepotAlertesSql
    ServiceAlertes --> DepotAlertes
    ServiceAlertes ..> Alerte
```

Principes SOLID appliqués :

| Principe | Où |
|---|---|
| Responsabilité unique | `MoteurRegles` évalue, `ServiceAlertes` filtre et enregistre, `DepotAlertesSql` écrit en base, `Ingestor` orchestre |
| Ouvert / fermé | une règle R6 = une nouvelle sous-classe de `Regle` ajoutée à `regles_par_defaut()` ; `MoteurRegles` n'est pas modifié (test `test_nouvelle_regle_sans_modifier_le_moteur`) |
| Substitution de Liskov | toute sous-classe de `Regle` est utilisable par le moteur ; `DepotAlertesMemoire` remplace `DepotAlertesSql` dans les tests |
| Ségrégation des interfaces | `DepotAlertes` n'expose que les deux opérations utiles au service |
| Inversion de dépendance | `ServiceAlertes` dépend de l'abstraction `DepotAlertes`, l'implémentation SQL est injectée par l'`Ingestor` |

### 5.4 Diagramme de séquence : ingestion et alertes

```mermaid
sequenceDiagram
    actor S as Superviseur
    participant UI as Interface web
    participant API as API FastAPI
    participant OS as OpenSky / jeu de données / simulateur
    participant ING as Ingestor
    participant M as MoteurRegles
    participant R as Regle (R1..R5)
    participant SA as ServiceAlertes
    participant D as DepotAlertesSql
    participant DB as PostgreSQL

    S->>UI: clic « Ingérer »
    UI->>API: POST /api/ingest/... (JWT)
    API->>API: vérifie le rôle Superviseur
    API->>OS: récupère les vecteurs d'état
    OS-->>API: observations
    API->>ING: ingest_batch(observations)
    loop chaque observation (ordre chronologique)
        ING->>ING: Aeronef(icao24) — rejet si adresse invalide
        ING->>DB: upsert aircraft, insert observation
        ING->>M: evaluer(courante, précédente)
        loop chaque règle active
            M->>R: evaluer(courante, précédente)
            R-->>M: Alerte ou None
        end
        M-->>ING: list[Alerte]
        ING->>SA: traiter(alertes, observation_id)
        SA->>D: date_derniere_alerte(icao24, code)
        D-->>SA: date (cache, sinon SELECT max)
        SA->>D: enregistrer(alerte) si hors fenêtre anti-spam
        D->>DB: INSERT alerts
    end
    ING-->>API: bilan (observations, rejets, alertes par règle)
    API-->>UI: 200 JSON
```

### 5.5 Diagramme de composants

```mermaid
flowchart TB
    subgraph Client["Navigateur"]
        SPA["Interface web<br/>JS · Leaflet · CesiumJS · Chart.js"]
    end

    subgraph Web["Conteneur web — FastAPI / uvicorn"]
        direction TB
        subgraph API["Couche API (app/routers)"]
            AUTH["auth<br/>JWT + rôles"]
            ROUT["aircraft · alerts · rules<br/>dashboard · ingest"]
        end
        subgraph SRV["Services (app/services)"]
            ING["ingest<br/>(Ingestor)"]
            SRC["opensky · dataset · simulator"]
            AI["anomaly<br/>(module IA)"]
        end
        subgraph DOM["Domaine (app/domain) — sans dépendance technique"]
            MOT["MoteurRegles + Regle R1..R5"]
            ALR["ServiceAlertes"]
            ITF(["«interface» DepotAlertes"])
            ENT["Aeronef · Alerte · ObservationData"]
        end
        subgraph INF["Infrastructure"]
            REPO["repositories<br/>DepotAlertesSql"]
            ORM["models + database<br/>SQLAlchemy"]
        end
    end

    DB[("PostgreSQL 16")]
    OS[["OpenSky Network"]]

    SPA -->|"HTTPS · Bearer JWT"| AUTH --> ROUT
    ROUT --> ING
    ROUT --> AI
    ROUT --> ORM
    ING --> SRC
    SRC -->|httpx| OS
    ING --> MOT --> ENT
    ING --> ALR --> ITF
    REPO -. implémente .-> ITF
    REPO --> ORM --> DB
```

Les flèches vont toujours vers le domaine : le domaine ne connaît ni FastAPI ni SQLAlchemy, ce qui permet de le tester sans base (`tests/test_domaine.py`, `tests/test_regles.py`).

## 6. Choix technologiques

| Besoin | Choix | Justification |
|---|---|---|
| API | FastAPI | imposé par la fiche ; validation Pydantic, OpenAPI automatique (`/docs`) |
| Persistance | SQLAlchemy 2 + PostgreSQL 16 | imposé ; SQLite en dev/tests grâce à `DATABASE_URL` |
| Authentification | PyJWT + PBKDF2 (stdlib) | pas de dépendance cryptographique supplémentaire |
| Front | HTML/CSS/JS vanilla | simplicité, aucun build ; servi par FastAPI |
| Carte / graphiques | Leaflet, Chart.js (npm, embarqués) | pas de CDN, fonctionne hors-ligne (hors tuiles) |
| Données | OpenSky REST + échantillons S3 publics | accès libre, sans compte |
| Tests / qualité | pytest, pytest-cov, Ruff, Black, Playwright | couverture, lint (PEP 8, PEP 257, annotations), formatage, vérification UI de bout en bout |
| Conception | POO : classes abstraites (`abc`), héritage, polymorphisme, SOLID | règles extensibles sans modifier le moteur, domaine testable sans base |
| DevOps | Docker, docker-compose, GitHub Actions, GHCR | cycle complet build → test → image |

## 7. Plan de tests

| Niveau | Contenu | Fichier |
|---|---|---|
| Unitaire — domaine | validation d'`Aeronef` et d'`Alerte` (`ValueError`), `__str__`, criticité, acquittement, rejet d'une adresse invalide à l'ingestion | `tests/test_domaine.py` |
| Unitaire — règles | au moins un test par règle R1–R5, seuil exact non déclenché, cap circulaire (350→20), règle désactivée, seuil invalide refusé, observations non consécutives / au sol / inversées, valeurs manquantes, **règle R6 ajoutée sans modifier le moteur** | `tests/test_regles.py` |
| Unitaire — alertes | anti-spam (seuil exact, par règle), interface abstraite, dépôt SQL, ingestion avec dépôt en mémoire | `tests/test_service_alertes.py` |
| Unitaire — services | hachage, simulateur déterministe, scores d'anomalie | `tests/test_services.py` |
| Intégration (TestClient, SQLite temporaire) | authentification requise, 401/403 par rôle, inscription, parcours simuler → rechercher → trajectoire → alertes → acquittement → dashboard, changement de seuil, anti-spam, endpoints IA, OpenSky (succès, 429, 500, JSON invalide, réseau coupé), chargement de dataset | `tests/test_api.py` |
| Bout en bout | captures Playwright de chaque onglet, absence d'erreur console JS, masquage des onglets Superviseur | `scripts/ui_check.py` |
| CI | Ruff, Black, pytest ≥ 85 %, validation compose dev/prod, build des images dev et prod, test de fumée `/api/health` | `.github/workflows/ci.yml` |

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
