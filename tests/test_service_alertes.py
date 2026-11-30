"""Tests du service d'alertes et des dépôts (mémoire et SQLAlchemy)."""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.domain.alerte import Alerte
from app.domain.depot import DepotAlertes, DepotAlertesMemoire
from app.domain.observation import ObservationData
from app.domain.service_alertes import ANTI_SPAM_SECONDES, ServiceAlertes
from app.models import Aircraft, Alert
from app.repositories.alertes import DepotAlertesSql
from app.services.ingest import Ingestor

T0 = datetime(2026, 1, 1, 12, 0, 0)


def alerte(decalage: int = 0, code: str = "R3") -> Alerte:
    """Alerte valide à T0 + `decalage` secondes."""
    return Alerte(
        icao24="c0ffee",
        code_regle=code,
        horodatage=T0 + timedelta(seconds=decalage),
        valeur_observee=1500.0,
        seuil=1000.0,
        message="Saut d'altitude",
    )


def test_service_enregistre_une_alerte_nouvelle():
    depot = DepotAlertesMemoire()
    enregistrees = ServiceAlertes(depot).traiter([alerte()])
    assert len(enregistrees) == 1 and len(depot) == 1


def test_anti_spam_ignore_les_alertes_trop_proches():
    depot = DepotAlertesMemoire()
    service = ServiceAlertes(depot)
    service.traiter([alerte(0)])
    assert service.traiter([alerte(ANTI_SPAM_SECONDES - 1)]) == []
    assert len(service.traiter([alerte(ANTI_SPAM_SECONDES)])) == 1
    assert len(depot) == 2


def test_anti_spam_par_regle():
    service = ServiceAlertes(DepotAlertesMemoire())
    service.traiter([alerte(0, "R3")])
    # Une autre règle sur le même avion n'est pas un doublon.
    assert len(service.traiter([alerte(10, "R4")])) == 1


def test_delai_anti_spam_negatif_refuse():
    with pytest.raises(ValueError):
        ServiceAlertes(DepotAlertesMemoire(), delai_anti_spam=-1)


def test_depot_abstrait_non_instanciable():
    with pytest.raises(TypeError):
        DepotAlertes()


def test_depot_sql_enregistre_en_base(db):
    db.add(Aircraft(icao24="c0ffee", first_seen=T0, last_seen=T0))
    depot = DepotAlertesSql(db)
    assert depot.date_derniere_alerte("c0ffee", "R3") is None
    ServiceAlertes(depot).traiter([alerte(0)])
    db.commit()
    ligne = db.scalar(select(Alert))
    assert ligne.rule_code == "R3" and ligne.severity == "medium"
    assert ligne.status == "open"
    # Un nouveau dépôt relit la date en base (pas seulement le cache).
    assert DepotAlertesSql(db).date_derniere_alerte("c0ffee", "R3") == T0


def test_ingestion_avec_un_depot_en_memoire(db):
    # Inversion de dépendance : l'ingestion fonctionne avec n'importe quel
    # dépôt, ici sans écrire une seule alerte en base.
    depot = DepotAlertesMemoire()
    ingestor = Ingestor(db, depot=depot)
    for decalage, altitude in [(0, 10000.0), (30, 12000.0)]:
        ingestor.add(
            ObservationData(
                icao24="c0ffee",
                fetched_at=T0 + timedelta(seconds=decalage),
                baro_altitude=altitude,
            )
        )
    db.commit()
    assert [a.code_regle for a in depot.alertes] == ["R3"]
    assert db.scalar(select(Alert)) is None
