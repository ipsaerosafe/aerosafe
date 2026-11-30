"""Classe Aeronef : un aéronef suivi par AeroSafe.

L'adresse ICAO24 identifie l'aéronef de façon unique. Elle est validée à la
construction pour qu'aucune observation mal formée n'entre dans la base.
"""

import re

LONGUEUR_ICAO24 = 6
LONGUEUR_MAX_INDICATIF = 16
FORMAT_ICAO24 = re.compile(r"^[0-9a-f]{6}$")


def normaliser_icao24(icao24: str) -> str:
    """Met une adresse ICAO24 au format canonique et la valide.

    Args:
        icao24: adresse transpondeur, éventuellement en majuscules ou
            entourée d'espaces (ex. " 3C6444 ").

    Returns:
        L'adresse en minuscules, sans espaces (ex. "3c6444").

    Raises:
        ValueError: si l'adresse ne fait pas 6 caractères hexadécimaux.
    """
    if not isinstance(icao24, str):
        raise ValueError("L'adresse ICAO24 doit être une chaîne de caractères")
    valeur = icao24.strip().lower()
    if not FORMAT_ICAO24.match(valeur):
        raise ValueError(
            f"Adresse ICAO24 invalide : {icao24!r} "
            f"({LONGUEUR_ICAO24} caractères hexadécimaux attendus)"
        )
    return valeur


class Aeronef:
    """Aéronef identifié par son adresse ICAO24.

    Les attributs sont privés : l'indicatif et le pays ne changent qu'à
    travers des méthodes qui vérifient les valeurs reçues.

    Attributes:
        icao24: adresse transpondeur normalisée (lecture seule).
        indicatif: indicatif radio courant, ou None s'il est inconnu.
        pays_origine: pays d'immatriculation, ou None s'il est inconnu.
    """

    def __init__(
        self,
        icao24: str,
        indicatif: str | None = None,
        pays_origine: str | None = None,
    ) -> None:
        """Crée un aéronef après validation de ses données.

        Args:
            icao24: adresse transpondeur (6 caractères hexadécimaux).
            indicatif: indicatif radio, facultatif.
            pays_origine: pays d'immatriculation, facultatif.

        Raises:
            ValueError: si l'adresse ou l'indicatif est invalide.
        """
        self._icao24 = normaliser_icao24(icao24)
        self._indicatif: str | None = None
        self._pays_origine: str | None = None
        self.changer_indicatif(indicatif)
        self.changer_pays_origine(pays_origine)

    @property
    def icao24(self) -> str:
        """Adresse ICAO24, fixée à la création."""
        return self._icao24

    @property
    def indicatif(self) -> str | None:
        """Indicatif radio courant (ex. "AFR1234")."""
        return self._indicatif

    @property
    def pays_origine(self) -> str | None:
        """Pays d'immatriculation déclaré par le transpondeur."""
        return self._pays_origine

    def changer_indicatif(self, indicatif: str | None) -> None:
        """Met à jour l'indicatif radio.

        Une valeur vide ou None ne remplace pas un indicatif déjà connu :
        OpenSky renvoie souvent un indicatif vide entre deux messages.

        Args:
            indicatif: nouvel indicatif, ou None.

        Raises:
            ValueError: si l'indicatif dépasse 16 caractères.
        """
        if indicatif is None or not indicatif.strip():
            return
        valeur = indicatif.strip().upper()
        if len(valeur) > LONGUEUR_MAX_INDICATIF:
            raise ValueError(
                f"Indicatif trop long : {valeur!r} "
                f"(maximum {LONGUEUR_MAX_INDICATIF} caractères)"
            )
        self._indicatif = valeur

    def changer_pays_origine(self, pays: str | None) -> None:
        """Met à jour le pays d'origine si une valeur est fournie.

        Args:
            pays: nom du pays, ou None pour garder la valeur actuelle.
        """
        if pays is not None and pays.strip():
            self._pays_origine = pays.strip()

    def __eq__(self, autre: object) -> bool:
        """Deux aéronefs sont égaux s'ils ont la même adresse ICAO24.

        Args:
            autre: objet comparé.

        Returns:
            True si `autre` est un Aeronef de même adresse.
        """
        if not isinstance(autre, Aeronef):
            return NotImplemented
        return self._icao24 == autre._icao24

    def __hash__(self) -> int:
        """Hache sur l'adresse ICAO24, cohérent avec __eq__.

        Returns:
            Le hash de l'adresse.
        """
        return hash(self._icao24)

    def __str__(self) -> str:
        """Représentation lisible, utilisée dans les journaux.

        Returns:
            Par exemple "Aéronef 3c6444 (DLH4AB, Germany)".
        """
        details = ", ".join(
            valeur
            for valeur in (self._indicatif, self._pays_origine)
            if valeur
        )
        suffixe = f" ({details})" if details else ""
        return f"Aéronef {self._icao24}{suffixe}"
