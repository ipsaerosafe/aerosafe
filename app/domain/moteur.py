"""Moteur de règles : applique une liste de règles à une observation.

Le moteur ne connaît que la classe abstraite Regle. Il ne sait ni quelles
règles existent ni comment elles mesurent : c'est ce qui permet d'ajouter
une règle sans le modifier (principe ouvert/fermé).
"""

from collections.abc import Iterable

from app.domain.alerte import Alerte
from app.domain.observation import ObservationData
from app.domain.regles import Regle, regles_par_defaut


class MoteurRegles:
    """Évalue un ensemble de règles métier.

    Attributes:
        regles: règles évaluées, dans l'ordre de la liste.
    """

    def __init__(self, regles: Iterable[Regle] | None = None) -> None:
        """Crée un moteur.

        Args:
            regles: règles à appliquer ; le catalogue par défaut si None.

        Raises:
            ValueError: si deux règles portent le même code.
        """
        self.regles = regles_par_defaut() if regles is None else list(regles)
        codes = [regle.code for regle in self.regles]
        if len(codes) != len(set(codes)):
            raise ValueError(f"Codes de règles en double : {codes}")

    def evaluer(
        self, courante: ObservationData, precedente: ObservationData | None
    ) -> list[Alerte]:
        """Applique chaque règle à l'observation courante.

        Args:
            courante: observation à évaluer.
            precedente: observation précédente du même aéronef, ou None.

        Returns:
            Les alertes déclenchées, dans l'ordre des règles (liste vide si
            l'observation est normale).
        """
        alertes = []
        for regle in self.regles:
            alerte = regle.evaluer(courante, precedente)
            if alerte is not None:
                alertes.append(alerte)
        return alertes

    def __str__(self) -> str:
        """Liste des règles actives.

        Returns:
            Par exemple "MoteurRegles(R1, R2, R3, R4, R5)".
        """
        actives = ", ".join(r.code for r in self.regles if r.active)
        return f"MoteurRegles({actives})"
