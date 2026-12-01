# Démonstration en 10 minutes

Parcours conseillé pour le livrable 2 (fonctionne hors-ligne grâce au simulateur).

| Temps | Profil | Action | Ce que l'on montre |
|---|---|---|---|
| 0:00 | | page de connexion, puis `/docs` | authentification, API FastAPI documentée |
| 1:00 | Superviseur | Dashboard → **Simuler du trafic** | ingestion → moteur de règles → alertes enregistrées |
| 2:30 | Superviseur | Dashboard | KPI, alertes par règle R1-R5 et par criticité, chronologie, top 5 |
| 4:00 | Superviseur | Carte & recherche → avion avec le plus d'alertes | trajectoire sur la carte (points d'alerte en rouge), altitude, vitesse, cap, statistiques |
| 5:30 | Superviseur | Alertes → filtrer par règle, **Acquitter** puis **Rouvrir** | contenu d'une alerte : aéronef, règle, date, criticité, valeur, seuil, message |
| 6:30 | Superviseur | Règles → baisser le seuil de R3, simuler à nouveau | seuils paramétrables, plus d'alertes R3 |
| 7:30 | Superviseur | Dashboard → comparaison règles / IA | module IA (bonus) : score d'anomalie |
| 8:30 | Utilisateur | se reconnecter en `user` | onglets Superviseur masqués, acquittement refusé (403) |
| 9:15 | | GitHub : PR, Actions, tag `v2.0` | branches, revue, CI/CD, versions |
