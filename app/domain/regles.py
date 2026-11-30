"""Règles métier R1 à R5, sous forme de hiérarchie de classes.

Chaque règle hérite de Regle et fournit sa propre méthode mesurer().
Le moteur appelle evaluer() sur chacune sans savoir laquelle il manipule
(polymorphisme). Ajouter une règle R6 revient à écrire une nouvelle
sous-classe et à l'ajouter à regles_par_defaut() : le moteur ne change pas.

Les seuils ci-dessous sont des valeurs par défaut. En production, ils
sont lus dans la table `rules` et modifiables par un superviseur.
"""

from abc import ABC, abstractmethod
from datetime import datetime

from app.domain.alerte import Alerte
from app.domain.observation import (
    ObservationData,
    ecart_cap,
    ecart_secondes,
    sont_comparables,
)

SEUIL_DERNIER_CONTACT = 60.0  # secondes
SEUIL_POSITION_ANCIENNE = 60.0  # secondes
SEUIL_ALTITUDE = 1000.0  # mètres
SEUIL_VITESSE = 50.0  # m/s
SEUIL_CAP = 45.0  # degrés


def _formater(valeur: float | None) -> str:
    """Affiche une valeur numérique arrondie, ou "n/d" si elle manque.

    Args:
        valeur: nombre à afficher, ou None.

    Returns:
        La valeur arrondie à l'unité, ou "n/d".
    """
    return "n/d" if valeur is None else f"{valeur:.0f}"


class Regle(ABC):
    """Règle métier abstraite.

    Une sous-classe définit son code, son nom, son unité, son seuil par
    défaut et la façon de mesurer l'observation (mesurer). La comparaison
    au seuil et la création de l'alerte sont communes et restent ici.

    Attributes:
        code: identifiant court de la règle (ex. "R3").
        nom: intitulé affiché dans l'interface.
        description: explication détaillée de la règle.
        unite: unité de la valeur mesurée.
        SEUIL_PAR_DEFAUT: seuil utilisé si aucun n'est configuré.
    """

    code: str = ""
    nom: str = ""
    description: str = ""
    unite: str = ""
    SEUIL_PAR_DEFAUT: float = 0.0

    def __init__(
        self, seuil: float | None = None, active: bool = True
    ) -> None:
        """Crée la règle avec un seuil validé.

        Args:
            seuil: seuil de déclenchement ; SEUIL_PAR_DEFAUT si None.
            active: False pour désactiver la règle sans la supprimer.

        Raises:
            ValueError: si le seuil n'est pas strictement positif.
        """
        self._seuil = 0.0
        self.seuil = self.SEUIL_PAR_DEFAUT if seuil is None else seuil
        self.active = active

    @property
    def seuil(self) -> float:
        """Seuil au-delà duquel la règle se déclenche."""
        return self._seuil

    @seuil.setter
    def seuil(self, valeur: float) -> None:
        """Modifie le seuil après vérification.

        Args:
            valeur: nouveau seuil.

        Raises:
            ValueError: si le seuil n'est pas strictement positif.
        """
        if valeur <= 0:
            raise ValueError(
                f"Seuil invalide pour {self.code} : {valeur} "
                "(il doit être strictement positif)"
            )
        self._seuil = float(valeur)

    @abstractmethod
    def mesurer(
        self, courante: ObservationData, precedente: ObservationData | None
    ) -> float | None:
        """Calcule la grandeur surveillée par la règle.

        Args:
            courante: observation à évaluer.
            precedente: observation précédente du même aéronef, ou None.

        Returns:
            La valeur à comparer au seuil, ou None si elle ne peut pas être
            calculée (donnée manquante, observations non comparables).
        """

    @abstractmethod
    def expliquer(
        self,
        courante: ObservationData,
        precedente: ObservationData | None,
        valeur: float,
    ) -> str:
        """Rédige le message de l'alerte.

        Args:
            courante: observation qui déclenche la règle.
            precedente: observation précédente, ou None.
            valeur: valeur mesurée, supérieure au seuil.

        Returns:
            Un message lisible par un superviseur.
        """

    def afficher(self, valeur: float) -> str:
        """Formate une valeur avec l'unité de la règle.

        Args:
            valeur: valeur à afficher.

        Returns:
            Par exemple "1500 m" ou "30°" (pas d'espace avant le degré).
        """
        return f"{valeur:.0f}{self._separateur()}{self.unite}"

    def _separateur(self) -> str:
        """Espace entre une valeur et son unité.

        Returns:
            "" pour les degrés (on écrit 45°), " " sinon (on écrit 60 s).
        """
        return "" if self.unite == "°" else " "

    def valeur_precedente(
        self, precedente: ObservationData | None
    ) -> float | None:
        """Valeur de référence enregistrée avec l'alerte.

        Args:
            precedente: observation précédente, ou None.

        Returns:
            None par défaut ; les sous-classes peuvent la préciser.
        """
        return None

    def evaluer(
        self, courante: ObservationData, precedente: ObservationData | None
    ) -> Alerte | None:
        """Applique la règle à une observation.

        Args:
            courante: observation à évaluer.
            precedente: observation précédente du même aéronef, ou None.

        Returns:
            Une Alerte si la valeur mesurée dépasse strictement le seuil,
            sinon None (règle inactive, donnée manquante ou valeur normale).
        """
        if not self.active:
            return None
        valeur = self.mesurer(courante, precedente)
        if valeur is None or valeur <= self._seuil:
            return None
        return Alerte(
            icao24=courante.icao24,
            code_regle=self.code,
            horodatage=courante.fetched_at,
            valeur_observee=valeur,
            seuil=self._seuil,
            message=self.expliquer(courante, precedente, valeur),
            valeur_precedente=self.valeur_precedente(precedente),
        )

    def __str__(self) -> str:
        """Résumé de la règle et de son seuil.

        Returns:
            Par exemple "R3 Variation importante d'altitude (> 1000 m)".
        """
        etat = "" if self.active else " [désactivée]"
        seuil = f"{self._seuil:g}{self._separateur()}{self.unite}"
        return f"{self.code} {self.nom} (> {seuil}){etat}"


class RegleAnciennete(Regle):
    """Règle sur l'âge d'un horodatage (R1, R2).

    La valeur mesurée est le temps écoulé entre l'instant d'observation et
    l'horodatage désigné par CHAMP.
    """

    CHAMP: str = ""

    def _age(self, observation: ObservationData | None) -> float | None:
        """Âge de l'horodatage CHAMP d'une observation.

        Args:
            observation: observation à examiner, ou None.

        Returns:
            L'âge en secondes, ou None si l'horodatage est absent.
        """
        if observation is None:
            return None
        horodatage: datetime | None = getattr(observation, self.CHAMP)
        if horodatage is None:
            return None
        return (observation.fetched_at - horodatage).total_seconds()

    def mesurer(
        self, courante: ObservationData, precedente: ObservationData | None
    ) -> float | None:
        """Âge de l'horodatage sur l'observation courante.

        Args:
            courante: observation à évaluer.
            precedente: non utilisée pour la mesure.

        Returns:
            L'âge en secondes, ou None.
        """
        return self._age(courante)

    def valeur_precedente(
        self, precedente: ObservationData | None
    ) -> float | None:
        """Âge du même horodatage sur l'observation précédente.

        Args:
            precedente: observation précédente, ou None.

        Returns:
            L'âge en secondes, ou None.
        """
        return self._age(precedente)


class RegleVariation(Regle):
    """Règle sur l'écart d'une grandeur entre deux observations (R3-R5).

    Ne s'applique que si les deux observations sont comparables (dans
    l'ordre, à moins de 15 minutes d'intervalle, pas toutes deux au sol).
    """

    CHAMP: str = ""
    GRANDEUR: str = ""  # nom affiché dans le message (ex. "Altitude")
    ACCORD: str = ""  # "e" quand la grandeur est féminine
    LIBELLE_ECART: str = "écart"

    def ecart(self, avant: float, apres: float) -> float:
        """Écart entre deux valeurs de la grandeur surveillée.

        Args:
            avant: valeur sur l'observation précédente.
            apres: valeur sur l'observation courante.

        Returns:
            L'écart absolu ; redéfini pour les grandeurs circulaires.
        """
        return abs(apres - avant)

    def mesurer(
        self, courante: ObservationData, precedente: ObservationData | None
    ) -> float | None:
        """Écart de CHAMP entre les deux observations.

        Args:
            courante: observation à évaluer.
            precedente: observation précédente, ou None.

        Returns:
            L'écart, ou None si les observations ne sont pas comparables
            ou si une des deux valeurs manque.
        """
        if not sont_comparables(courante, precedente):
            return None
        avant = getattr(precedente, self.CHAMP)
        apres = getattr(courante, self.CHAMP)
        if avant is None or apres is None:
            return None
        return self.ecart(avant, apres)

    def valeur_precedente(
        self, precedente: ObservationData | None
    ) -> float | None:
        """Valeur de CHAMP sur l'observation précédente.

        Args:
            precedente: observation précédente, ou None.

        Returns:
            La valeur, ou None.
        """
        return None if precedente is None else getattr(precedente, self.CHAMP)

    def expliquer(
        self,
        courante: ObservationData,
        precedente: ObservationData | None,
        valeur: float,
    ) -> str:
        """Message commun aux règles de variation.

        Args:
            courante: observation qui déclenche la règle.
            precedente: observation précédente (non None ici).
            valeur: écart mesuré.

        Returns:
            Par exemple "Altitude passée de 10000 m à 11500 m en 30 s
            (écart 1500 m, seuil 1000 m)."
        """
        avant = self.afficher(getattr(precedente, self.CHAMP))
        apres = self.afficher(getattr(courante, self.CHAMP))
        duree = ecart_secondes(courante, precedente)
        return (
            f"{self.GRANDEUR} passé{self.ACCORD} de {avant} à {apres} "
            f"en {duree:.0f} s ({self.LIBELLE_ECART} {self.afficher(valeur)}, "
            f"seuil {self.afficher(self.seuil)})."
        )


class RegleDernierContact(RegleAnciennete):
    """R1 : délai trop important depuis le dernier contact radio."""

    code = "R1"
    nom = "Délai depuis le dernier contact"
    description = (
        "Le dernier message reçu de l'aéronef est trop ancien par rapport "
        "à l'instant d'observation."
    )
    unite = "s"
    SEUIL_PAR_DEFAUT = SEUIL_DERNIER_CONTACT
    CHAMP = "last_contact"

    def expliquer(
        self,
        courante: ObservationData,
        precedente: ObservationData | None,
        valeur: float,
    ) -> str:
        """Message de R1.

        Args:
            courante: observation qui déclenche la règle.
            precedente: observation précédente, ou None.
            valeur: âge du dernier contact, en secondes.

        Returns:
            Le message explicatif de l'alerte.
        """
        precedent = _formater(self.valeur_precedente(precedente))
        return (
            f"Dernier contact il y a {valeur:.0f} s (observation "
            f"précédente : {precedent} s), seuil {self.seuil:.0f} s dépassé."
        )


class ReglePositionAncienne(RegleAnciennete):
    """R2 : position devenue trop ancienne."""

    code = "R2"
    nom = "Position trop ancienne"
    description = (
        "La dernière mise à jour de position est trop ancienne par rapport "
        "à l'instant d'observation."
    )
    unite = "s"
    SEUIL_PAR_DEFAUT = SEUIL_POSITION_ANCIENNE
    CHAMP = "time_position"

    def expliquer(
        self,
        courante: ObservationData,
        precedente: ObservationData | None,
        valeur: float,
    ) -> str:
        """Message de R2.

        Args:
            courante: observation qui déclenche la règle.
            precedente: observation précédente, ou None.
            valeur: âge de la position, en secondes.

        Returns:
            Le message explicatif de l'alerte.
        """
        precedent = _formater(self.valeur_precedente(precedente))
        return (
            f"Position vieille de {valeur:.0f} s (observation "
            f"précédente : {precedent} s), seuil {self.seuil:.0f} s dépassé."
        )


class RegleVariationAltitude(RegleVariation):
    """R3 : variation importante d'altitude barométrique."""

    code = "R3"
    nom = "Variation importante d'altitude"
    description = (
        "Écart d'altitude barométrique trop important entre deux "
        "observations consécutives (< 15 min)."
    )
    unite = "m"
    SEUIL_PAR_DEFAUT = SEUIL_ALTITUDE
    CHAMP = "baro_altitude"
    GRANDEUR = "Altitude"
    ACCORD = "e"


class RegleVariationVitesse(RegleVariation):
    """R4 : variation importante de vitesse sol."""

    code = "R4"
    nom = "Variation importante de vitesse"
    description = (
        "Écart de vitesse sol trop important entre deux observations "
        "consécutives (< 15 min)."
    )
    unite = "m/s"
    SEUIL_PAR_DEFAUT = SEUIL_VITESSE
    CHAMP = "velocity"
    GRANDEUR = "Vitesse"
    ACCORD = "e"


class RegleChangementCap(RegleVariation):
    """R5 : changement important de direction (calcul circulaire)."""

    code = "R5"
    nom = "Changement important de direction"
    description = (
        "Changement de cap trop important entre deux observations "
        "consécutives (< 15 min), calcul circulaire."
    )
    unite = "°"
    SEUIL_PAR_DEFAUT = SEUIL_CAP
    CHAMP = "heading"
    GRANDEUR = "Cap"
    LIBELLE_ECART = "changement"

    def ecart(self, avant: float, apres: float) -> float:
        """Écart circulaire entre deux caps.

        Args:
            avant: cap précédent, en degrés.
            apres: cap courant, en degrés.

        Returns:
            L'angle le plus court entre les deux caps, dans [0, 180].
        """
        return ecart_cap(apres, avant)


def regles_par_defaut() -> list[Regle]:
    """Catalogue des règles livrées avec AeroSafe.

    Returns:
        Une instance de chaque règle, avec son seuil par défaut. Pour
        ajouter R6, il suffit d'ajouter sa classe à cette liste.
    """
    return [
        RegleDernierContact(),
        ReglePositionAncienne(),
        RegleVariationAltitude(),
        RegleVariationVitesse(),
        RegleChangementCap(),
    ]
