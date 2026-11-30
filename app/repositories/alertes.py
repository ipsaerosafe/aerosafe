"""Dépôt d'alertes stocké en base (PostgreSQL ou SQLite) via SQLAlchemy."""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.alerte import Alerte, StatutAlerte
from app.domain.depot import DepotAlertes
from app.models import Alert


class DepotAlertesSql(DepotAlertes):
    """Lit et écrit les alertes dans la table `alerts`.

    Les dates de dernière alerte sont gardées en cache : lors d'un
    chargement de 200 000 lignes, on évite une requête par observation.
    Créer un dépôt par lot d'ingestion.
    """

    def __init__(self, db: Session) -> None:
        """Crée le dépôt sur une session ouverte.

        Args:
            db: session SQLAlchemy ; l'appelant gère le commit.
        """
        self.db = db
        self._dernieres: dict[tuple[str, str], datetime | None] = {}

    def date_derniere_alerte(
        self, icao24: str, code_regle: str
    ) -> datetime | None:
        """Date de la dernière alerte, lue une fois puis mise en cache.

        Args:
            icao24: adresse de l'aéronef.
            code_regle: code de la règle.

        Returns:
            L'horodatage le plus récent, ou None.
        """
        cle = (icao24, code_regle)
        if cle not in self._dernieres:
            self._dernieres[cle] = self.db.scalar(
                select(func.max(Alert.event_time)).where(
                    Alert.icao24 == icao24, Alert.rule_code == code_regle
                )
            )
        return self._dernieres[cle]

    def enregistrer(
        self, alerte: Alerte, observation_id: int | None = None
    ) -> None:
        """Ajoute une ligne dans `alerts` (sans commit).

        Args:
            alerte: alerte à conserver.
            observation_id: identifiant de l'observation déclencheuse.
        """
        self.db.add(
            Alert(
                icao24=alerte.icao24,
                rule_code=alerte.code_regle,
                severity=alerte.criticite.value,
                event_time=alerte.horodatage,
                observed_value=alerte.valeur_observee,
                threshold=alerte.seuil,
                message=alerte.message,
                observation_id=observation_id,
                status=StatutAlerte.OUVERTE.value,
            )
        )
        self._dernieres[(alerte.icao24, alerte.code_regle)] = alerte.horodatage
