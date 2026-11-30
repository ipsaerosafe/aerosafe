"""Tests unitaires des règles métier R1 à R5 et du moteur de règles."""

from datetime import datetime, timedelta

import pytest

from app.domain.alerte import Criticite
from app.domain.moteur import MoteurRegles
from app.domain.observation import ObservationData, ecart_cap
from app.domain.regles import (
    SEUIL_ALTITUDE,
    Regle,
    RegleChangementCap,
    RegleDernierContact,
    ReglePositionAncienne,
    RegleVariationAltitude,
    RegleVariationVitesse,
    regles_par_defaut,
)

T0 = datetime(2026, 1, 1, 12, 0, 0)


def obs(decalage: int = 0, **champs) -> ObservationData:
    """Observation normale à T0 + `decalage` secondes, modifiable."""
    instant = T0 + timedelta(seconds=decalage)
    valeurs = {
        "icao24": "abc123",
        "fetched_at": instant,
        "time_position": instant - timedelta(seconds=2),
        "last_contact": instant - timedelta(seconds=2),
        "baro_altitude": 10000.0,
        "velocity": 220.0,
        "heading": 90.0,
    }
    valeurs.update(champs)
    return ObservationData(**valeurs)


def codes(courante, precedente=None, moteur=None) -> set[str]:
    """Codes des règles déclenchées par le moteur."""
    moteur = moteur or MoteurRegles()
    return {a.code_regle for a in moteur.evaluer(courante, precedente)}


def test_observation_normale_sans_alerte():
    assert codes(obs(30), obs(0)) == set()


# --- R1 : dernier contact ------------------------------------------------


def test_r1_declenchee_au_dela_du_seuil():
    alerte = RegleDernierContact().evaluer(
        obs(0, last_contact=T0 - timedelta(seconds=61)), None
    )
    assert alerte is not None
    assert alerte.code_regle == "R1"
    assert alerte.valeur_observee == 61
    assert "il y a 61 s" in alerte.message


def test_r1_pas_declenchee_au_seuil_exact():
    exact = obs(0, last_contact=T0 - timedelta(seconds=60))
    assert RegleDernierContact().evaluer(exact, None) is None


# --- R2 : position ancienne ----------------------------------------------


def test_r2_position_trop_ancienne():
    courante = obs(0, time_position=T0 - timedelta(seconds=90))
    alerte = ReglePositionAncienne().evaluer(courante, obs(-30))
    assert alerte is not None and alerte.valeur_observee == 90
    assert alerte.valeur_precedente == 2  # âge sur l'observation précédente
    assert codes(courante) == {"R2"}


# --- R3 : altitude --------------------------------------------------------


def test_r3_saut_d_altitude():
    alerte = RegleVariationAltitude().evaluer(
        obs(30, baro_altitude=11500.0), obs(0)
    )
    assert alerte.valeur_observee == 1500
    assert alerte.valeur_precedente == 10000
    assert alerte.message == (
        "Altitude passée de 10000 m à 11500 m en 30 s "
        "(écart 1500 m, seuil 1000 m)."
    )


def test_r3_sous_le_seuil():
    assert codes(obs(30, baro_altitude=10900.0), obs(0)) == set()


# --- R4 : vitesse ---------------------------------------------------------


def test_r4_variation_de_vitesse():
    alerte = RegleVariationVitesse().evaluer(obs(30, velocity=290.0), obs(0))
    assert alerte.code_regle == "R4" and alerte.valeur_observee == 70
    assert "m/s" in alerte.message


# --- R5 : cap -------------------------------------------------------------


def test_r5_changement_de_cap():
    alerte = RegleChangementCap().evaluer(obs(30, heading=150.0), obs(0))
    assert alerte.code_regle == "R5" and alerte.valeur_observee == 60
    assert "de 90° à 150°" in alerte.message


def test_r5_calcul_circulaire():
    assert ecart_cap(350, 20) == 30
    assert ecart_cap(20, 350) == 30
    assert ecart_cap(0, 180) == 180
    assert codes(obs(30, heading=20.0), obs(0, heading=350.0)) == set()
    assert codes(obs(30, heading=60.0), obs(0, heading=350.0)) == {"R5"}


# --- Conditions communes aux règles de variation -------------------------


@pytest.mark.parametrize("ecart", [15 * 60, 20 * 60])
def test_variation_ignoree_si_observations_trop_espacees(ecart):
    courante = obs(ecart, baro_altitude=15000.0, velocity=300.0, heading=200.0)
    assert codes(courante, obs(0)) == set()


def test_variation_ignoree_sans_observation_precedente():
    assert codes(obs(0, baro_altitude=15000.0)) == set()


def test_variation_ignoree_si_ordre_inverse():
    assert codes(obs(0, baro_altitude=15000.0), obs(30)) == set()


def test_variation_ignoree_au_sol():
    courante = obs(30, heading=200.0, on_ground=True)
    assert codes(courante, obs(0, on_ground=True)) == set()


def test_valeurs_manquantes_sans_erreur():
    manquantes = obs(30, baro_altitude=None, velocity=None, heading=None)
    assert codes(manquantes, obs(0)) == set()
    assert codes(obs(0, last_contact=None, time_position=None)) == set()


# --- Seuils et activation ------------------------------------------------


def test_seuil_par_defaut_et_personnalise():
    assert RegleVariationAltitude().seuil == SEUIL_ALTITUDE
    regle = RegleVariationAltitude(seuil=100.0)
    assert regle.evaluer(obs(30, baro_altitude=10200.0), obs(0)) is not None


@pytest.mark.parametrize("seuil", [0, -10])
def test_seuil_invalide_refuse(seuil):
    with pytest.raises(ValueError):
        RegleVariationAltitude(seuil=seuil)
    regle = RegleVariationAltitude()
    with pytest.raises(ValueError):
        regle.seuil = seuil
    assert regle.seuil == SEUIL_ALTITUDE  # valeur inchangée après l'erreur


def test_regle_desactivee_ignoree():
    moteur = MoteurRegles([RegleVariationAltitude(active=False)])
    assert codes(obs(30, baro_altitude=15000.0), obs(0), moteur) == set()


def test_criticite_de_l_alerte():
    alerte = RegleVariationAltitude().evaluer(
        obs(30, baro_altitude=13500.0), obs(0)
    )
    assert alerte.criticite is Criticite.CRITIQUE  # 3 500 m = 3,5 x seuil


def test_str_d_une_regle():
    assert str(RegleVariationAltitude()) == (
        "R3 Variation importante d'altitude (> 1000 m)"
    )
    assert str(RegleChangementCap(active=False)) == (
        "R5 Changement important de direction (> 45°) [désactivée]"
    )


# --- Moteur et polymorphisme ---------------------------------------------


def test_catalogue_par_defaut():
    assert [r.code for r in regles_par_defaut()] == [
        "R1",
        "R2",
        "R3",
        "R4",
        "R5",
    ]
    assert all(isinstance(r, Regle) for r in regles_par_defaut())
    assert str(MoteurRegles()) == "MoteurRegles(R1, R2, R3, R4, R5)"


def test_plusieurs_regles_declenchees():
    courante = obs(
        30,
        baro_altitude=12000.0,
        velocity=300.0,
        last_contact=T0 - timedelta(seconds=40),
    )
    assert codes(courante, obs(0)) == {"R1", "R3", "R4"}


class RegleVitesseVerticale(Regle):
    """Règle R6 fictive : vitesse verticale trop forte."""

    code = "R6"
    nom = "Vitesse verticale excessive"
    unite = "m/s"
    SEUIL_PAR_DEFAUT = 30.0

    def mesurer(self, courante, precedente):
        """Valeur absolue de la vitesse verticale."""
        if courante.vertical_rate is None:
            return None
        return abs(courante.vertical_rate)

    def expliquer(self, courante, precedente, valeur):
        """Message de la règle fictive."""
        return f"Vitesse verticale de {valeur:.0f} m/s"


def test_nouvelle_regle_sans_modifier_le_moteur():
    # Ouvert/fermé : R6 est une nouvelle classe, le moteur n'a pas changé.
    moteur = MoteurRegles([*regles_par_defaut(), RegleVitesseVerticale()])
    assert codes(obs(30, vertical_rate=-45.0), obs(0), moteur) == {"R6"}


def test_regle_abstraite_non_instanciable():
    with pytest.raises(TypeError):
        Regle()


def test_codes_en_double_refuses():
    with pytest.raises(ValueError):
        MoteurRegles([RegleVariationAltitude(), RegleVariationAltitude()])
