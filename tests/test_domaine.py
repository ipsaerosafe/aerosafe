"""Tests unitaires des classes du domaine : Aeronef et Alerte."""

from datetime import datetime

import pytest

from app.domain.aeronef import Aeronef, normaliser_icao24
from app.domain.alerte import Alerte, Criticite, StatutAlerte
from app.domain.observation import ObservationData
from app.models import Alert
from app.services.ingest import ingest_batch

INSTANT = datetime(2026, 1, 1, 12, 0, 0)


def creer_alerte(**modifs) -> Alerte:
    """Construit une alerte valide, avec des champs modifiables."""
    champs = {
        "icao24": "3c6444",
        "code_regle": "R3",
        "horodatage": INSTANT,
        "valeur_observee": 1500.0,
        "seuil": 1000.0,
        "message": "Altitude passée de 10000 m à 11500 m",
    }
    champs.update(modifs)
    return Alerte(**champs)


# --- Aeronef -------------------------------------------------------------


def test_aeronef_normalise_l_adresse():
    aeronef = Aeronef(" 3C6444 ", indicatif="dlh4ab ", pays_origine="Germany")
    assert aeronef.icao24 == "3c6444"
    assert aeronef.indicatif == "DLH4AB"
    assert str(aeronef) == "Aéronef 3c6444 (DLH4AB, Germany)"


@pytest.mark.parametrize("adresse", ["", "3c644", "3c64444", "zzzzzz", None])
def test_aeronef_refuse_une_adresse_invalide(adresse):
    with pytest.raises(ValueError):
        Aeronef(adresse)


def test_aeronef_garde_l_indicatif_si_le_nouveau_est_vide():
    aeronef = Aeronef("3c6444", indicatif="AFR12")
    aeronef.changer_indicatif("   ")
    aeronef.changer_indicatif(None)
    assert aeronef.indicatif == "AFR12"


def test_aeronef_refuse_un_indicatif_trop_long():
    aeronef = Aeronef("3c6444")
    with pytest.raises(ValueError):
        aeronef.changer_indicatif("X" * 17)


def test_aeronef_l_adresse_n_est_pas_modifiable():
    aeronef = Aeronef("3c6444")
    with pytest.raises(AttributeError):
        aeronef.icao24 = "abcdef"


def test_aeronefs_egaux_si_meme_adresse():
    assert Aeronef("3c6444") == Aeronef("3C6444", indicatif="DLH4AB")
    assert len({Aeronef("3c6444"), Aeronef("3c6444")}) == 1
    assert str(Aeronef("abcdef")) == "Aéronef abcdef"


def test_normaliser_icao24():
    assert normaliser_icao24("ABCDEF") == "abcdef"


# --- Alerte --------------------------------------------------------------


def test_alerte_valide():
    alerte = creer_alerte()
    assert alerte.code_regle == "R3"
    assert alerte.criticite is Criticite.MOYENNE
    assert str(alerte).startswith("[R3/medium] 3c6444 @ 2026-01-01 12:00:00")


@pytest.mark.parametrize(
    "modif",
    [
        {"seuil": 0},
        {"seuil": -5},
        {"valeur_observee": -1},
        {"message": "  "},
        {"code_regle": ""},
        {"icao24": "pas-hexa"},
        {"horodatage": "2026-01-01"},
    ],
)
def test_alerte_refuse_les_valeurs_invalides(modif):
    with pytest.raises(ValueError):
        creer_alerte(**modif)


def test_statut_d_une_alerte_enregistree():
    ligne = Alert(status=StatutAlerte.OUVERTE.value)
    ligne.change_status("acknowledged")
    assert ligne.status == StatutAlerte.ACQUITTEE.value
    ligne.change_status("open")  # un superviseur peut rouvrir
    assert ligne.status == "open"
    with pytest.raises(ValueError):
        ligne.change_status("closed")
    assert ligne.status == "open"  # valeur inchangée après l'erreur


@pytest.mark.parametrize(
    "valeur,attendue",
    [
        (1000, Criticite.MOYENNE),
        (1999, Criticite.MOYENNE),
        (2000, Criticite.ELEVEE),
        (2999, Criticite.ELEVEE),
        (3000, Criticite.CRITIQUE),
    ],
)
def test_criticite_selon_le_depassement(valeur, attendue):
    assert Criticite.depuis_depassement(valeur, 1000) is attendue
    assert creer_alerte(valeur_observee=valeur).criticite is attendue


# --- Utilisation dans l'ingestion ----------------------------------------


def test_ingestion_rejette_une_adresse_invalide(db):
    valide = ObservationData(icao24="ABCDEF", fetched_at=INSTANT)
    invalide = ObservationData(icao24="xyz", fetched_at=INSTANT)
    resultat = ingest_batch(db, [valide, invalide])
    assert resultat.observations == 1
    assert resultat.rejected == 1
    assert resultat.as_dict()["rejected"] == 1
