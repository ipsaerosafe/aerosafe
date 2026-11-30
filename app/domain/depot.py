"""Interface d'accès aux alertes enregistrées (inversion de dépendance).

Le service d'alertes dépend de cette abstraction et non de PostgreSQL.
L'implémentation SQLAlchemy est dans app/repositories/alertes.py ; une
implémentation en mémoire sert aux tests et aux démonstrations.
"""

from abc import ABC, abstractmethod
from datetime import datetime

from app.domain.alerte import Alerte


class DepotAlertes(ABC):
    """Stockage des alertes, quelle que soit la technologie utilisée."""

    @abstractmethod
    def date_derniere_alerte(
        self, icao24: str, code_regle: str
    ) -> datetime | None:
        """Date de la dernière alerte d'un aéronef pour une règle.

        Args:
            icao24: adresse de l'aéronef.
            code_regle: code de la règle (ex. "R3").

        Returns:
            L'horodatage de la dernière alerte, ou None s'il n'y en a pas.
        """

    @abstractmethod
    def enregistrer(
        self, alerte: Alerte, observation_id: int | None = None
    ) -> None:
        """Enregistre une alerte.

        Args:
            alerte: alerte à conserver.
            observation_id: observation qui l'a déclenchée, si connue.
        """


class DepotAlertesMemoire(DepotAlertes):
    """Dépôt en mémoire, sans base de données.

    Attributes:
        alertes: alertes enregistrées, dans l'ordre d'arrivée.
    """

    def __init__(self) -> None:
        """Crée un dépôt vide."""
        self.alertes: list[Alerte] = []

    def date_derniere_alerte(
        self, icao24: str, code_regle: str
    ) -> datetime | None:
        """Date de la dernière alerte d'un aéronef pour une règle.

        Args:
            icao24: adresse de l'aéronef.
            code_regle: code de la règle.

        Returns:
            L'horodatage le plus récent, ou None.
        """
        dates = [
            alerte.horodatage
            for alerte in self.alertes
            if alerte.icao24 == icao24 and alerte.code_regle == code_regle
        ]
        return max(dates, default=None)

    def enregistrer(
        self, alerte: Alerte, observation_id: int | None = None
    ) -> None:
        """Ajoute l'alerte à la liste.

        Args:
            alerte: alerte à conserver.
            observation_id: ignoré en mémoire.
        """
        self.alertes.append(alerte)

    def __len__(self) -> int:
        """Nombre d'alertes enregistrées.

        Returns:
            La taille du dépôt.
        """
        return len(self.alertes)
