"""Classe Alerte : résultat du déclenchement d'une règle métier.

Une alerte contient ce que demande la fiche projet : l'aéronef, la règle,
la date et l'heure, la criticité, la valeur observée, le seuil et un message
explicatif. Elle refuse toute valeur incohérente dès sa construction.
"""

from datetime import datetime
from enum import Enum

from app.domain.aeronef import normaliser_icao24

# Paliers de criticité, exprimés en multiples du seuil de la règle.
RATIO_ELEVEE = 2.0
RATIO_CRITIQUE = 3.0


class Criticite(Enum):
    """Niveau de criticité d'une alerte.

    Les valeurs sont celles stockées en base et renvoyées par l'API.
    """

    MOYENNE = "medium"
    ELEVEE = "high"
    CRITIQUE = "critical"

    @classmethod
    def depuis_depassement(cls, valeur: float, seuil: float) -> "Criticite":
        """Déduit la criticité de l'ampleur du dépassement du seuil.

        Args:
            valeur: valeur observée (supérieure au seuil).
            seuil: seuil de la règle, strictement positif.

        Returns:
            MOYENNE en dessous de 2 fois le seuil, ELEVEE en dessous de
            3 fois, CRITIQUE au-delà.
        """
        if seuil <= 0:
            return cls.MOYENNE
        ratio = valeur / seuil
        if ratio >= RATIO_CRITIQUE:
            return cls.CRITIQUE
        if ratio >= RATIO_ELEVEE:
            return cls.ELEVEE
        return cls.MOYENNE


class StatutAlerte(Enum):
    """Cycle de vie d'une alerte : ouverte, puis acquittée."""

    OUVERTE = "open"
    ACQUITTEE = "acknowledged"


class Alerte:
    """Alerte AeroSafe générée par une règle.

    Attributes:
        icao24: aéronef concerné.
        code_regle: code de la règle déclenchée (R1 à R5).
        horodatage: instant de l'observation qui a déclenché la règle.
        valeur_observee: mesure qui a dépassé le seuil.
        seuil: seuil en vigueur au moment de l'évaluation.
        message: explication lisible par un superviseur.
        valeur_precedente: valeur de l'observation précédente, si utile.
    """

    def __init__(
        self,
        icao24: str,
        code_regle: str,
        horodatage: datetime,
        valeur_observee: float,
        seuil: float,
        message: str,
        valeur_precedente: float | None = None,
    ) -> None:
        """Crée une alerte après validation de chaque champ.

        Args:
            icao24: adresse de l'aéronef.
            code_regle: code de la règle, non vide.
            horodatage: date et heure de l'événement.
            valeur_observee: valeur mesurée, positive ou nulle.
            seuil: seuil de la règle, strictement positif.
            message: texte explicatif, non vide.
            valeur_precedente: valeur de l'observation précédente.

        Raises:
            ValueError: si un champ est absent ou incohérent.
        """
        if not code_regle or not code_regle.strip():
            raise ValueError("Le code de la règle est obligatoire")
        if not isinstance(horodatage, datetime):
            raise ValueError("L'horodatage doit être un datetime")
        if seuil <= 0:
            raise ValueError(f"Le seuil doit être positif, reçu {seuil}")
        if valeur_observee < 0:
            raise ValueError(
                "La valeur observée doit être positive, "
                f"reçu {valeur_observee}"
            )
        if not message or not message.strip():
            raise ValueError("Le message explicatif est obligatoire")
        self._icao24 = normaliser_icao24(icao24)
        self._code_regle = code_regle.strip().upper()
        self._horodatage = horodatage
        self._valeur_observee = float(valeur_observee)
        self._seuil = float(seuil)
        self._message = message.strip()
        self._valeur_precedente = valeur_precedente
        self._statut = StatutAlerte.OUVERTE

    @property
    def icao24(self) -> str:
        """Adresse de l'aéronef concerné."""
        return self._icao24

    @property
    def code_regle(self) -> str:
        """Code de la règle déclenchée."""
        return self._code_regle

    @property
    def horodatage(self) -> datetime:
        """Date et heure de l'observation fautive."""
        return self._horodatage

    @property
    def valeur_observee(self) -> float:
        """Valeur qui a dépassé le seuil."""
        return self._valeur_observee

    @property
    def seuil(self) -> float:
        """Seuil de la règle au moment de l'évaluation."""
        return self._seuil

    @property
    def message(self) -> str:
        """Message explicatif."""
        return self._message

    @property
    def valeur_precedente(self) -> float | None:
        """Valeur de l'observation précédente, ou None."""
        return self._valeur_precedente

    @property
    def criticite(self) -> Criticite:
        """Criticité calculée à partir du dépassement du seuil."""
        return Criticite.depuis_depassement(self._valeur_observee, self._seuil)

    @property
    def statut(self) -> StatutAlerte:
        """Statut courant de l'alerte."""
        return self._statut

    def acquitter(self) -> None:
        """Marque l'alerte comme prise en compte par un superviseur.

        Raises:
            ValueError: si l'alerte est déjà acquittée.
        """
        if self._statut is StatutAlerte.ACQUITTEE:
            raise ValueError("L'alerte est déjà acquittée")
        self._statut = StatutAlerte.ACQUITTEE

    def __str__(self) -> str:
        """Résumé d'une ligne, pratique dans les journaux.

        Returns:
            Par exemple "[R3/high] 3c6444 @ 2026-01-01 12:00:30 : ...".
        """
        return (
            f"[{self._code_regle}/{self.criticite.value}] {self._icao24} "
            f"@ {self._horodatage:%Y-%m-%d %H:%M:%S} : {self._message}"
        )
