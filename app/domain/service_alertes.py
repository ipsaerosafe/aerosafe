"""Service d'alertes : filtre les doublons puis enregistre les alertes.

Séparé du moteur de règles : le moteur dit ce qui est anormal, ce service
décide ce qui mérite d'être enregistré (anti-spam) et le confie au dépôt.
"""

from collections.abc import Iterable

from app.domain.alerte import Alerte
from app.domain.depot import DepotAlertes

# Une même règle qui reste déclenchée sur un avion produirait une alerte
# toutes les 10 s en direct : on n'en garde qu'une par minute.
ANTI_SPAM_SECONDES = 60


class ServiceAlertes:
    """Enregistre les alertes en évitant les répétitions.

    Attributes:
        depot: stockage utilisé, injecté à la construction.
        delai_anti_spam: délai minimal entre deux alertes identiques.
    """

    def __init__(
        self,
        depot: DepotAlertes,
        delai_anti_spam: float = ANTI_SPAM_SECONDES,
    ) -> None:
        """Crée le service.

        Args:
            depot: n'importe quelle implémentation de DepotAlertes.
            delai_anti_spam: délai en secondes, positif ou nul.

        Raises:
            ValueError: si le délai est négatif.
        """
        if delai_anti_spam < 0:
            raise ValueError("Le délai anti-spam ne peut pas être négatif")
        self.depot = depot
        self.delai_anti_spam = delai_anti_spam

    def est_doublon(self, alerte: Alerte) -> bool:
        """Indique si une alerte identique est trop récente.

        Args:
            alerte: alerte candidate.

        Returns:
            True si le même aéronef a déjà une alerte pour la même règle à
            moins de `delai_anti_spam` secondes.
        """
        derniere = self.depot.date_derniere_alerte(
            alerte.icao24, alerte.code_regle
        )
        if derniere is None:
            return False
        ecart = abs((alerte.horodatage - derniere).total_seconds())
        return ecart < self.delai_anti_spam

    def traiter(
        self, alertes: Iterable[Alerte], observation_id: int | None = None
    ) -> list[Alerte]:
        """Enregistre les alertes qui ne sont pas des doublons.

        Args:
            alertes: alertes produites par le moteur de règles.
            observation_id: observation à l'origine des alertes.

        Returns:
            Les alertes effectivement enregistrées.
        """
        enregistrees = []
        for alerte in alertes:
            if self.est_doublon(alerte):
                continue
            self.depot.enregistrer(alerte, observation_id)
            enregistrees.append(alerte)
        return enregistrees
