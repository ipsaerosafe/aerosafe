"""Observation d'un aéronef à un instant donné, et calculs associés.

Les noms de champs reprennent ceux de l'API OpenSky (baro_altitude,
velocity, heading...) pour que la correspondance avec la source reste
évidente.
"""

from dataclasses import dataclass
from datetime import datetime

# Au-delà de cet écart, deux observations ne sont plus « consécutives » :
# l'avion a pu atterrir, redécoller ou sortir de la couverture radio.
ECART_MAX_SECONDES = 15 * 60
DEMI_TOUR_DEGRES = 180
TOUR_COMPLET_DEGRES = 360


@dataclass(frozen=True)
class ObservationData:
    """Vecteur d'état d'un aéronef, tel que reçu d'OpenSky.

    Les valeurs manquantes valent None : OpenSky n'envoie pas toujours
    tous les champs. Les vitesses sont en m/s, les altitudes en mètres et
    les caps en degrés.
    """

    icao24: str
    fetched_at: datetime
    callsign: str | None = None
    origin_country: str | None = None
    time_position: datetime | None = None
    last_contact: datetime | None = None
    longitude: float | None = None
    latitude: float | None = None
    baro_altitude: float | None = None
    velocity: float | None = None
    heading: float | None = None
    vertical_rate: float | None = None
    on_ground: bool = False


def ecart_cap(cap_a: float, cap_b: float) -> float:
    """Plus petit angle entre deux caps, dans [0, 180].

    Les caps sont circulaires : passer de 350° à 20° est un virage de 30°,
    pas de 330°.

    Args:
        cap_a: premier cap, en degrés.
        cap_b: second cap, en degrés.

    Returns:
        L'écart angulaire en degrés.
    """
    difference = abs(cap_a - cap_b) % TOUR_COMPLET_DEGRES
    return min(difference, TOUR_COMPLET_DEGRES - difference)


def ecart_secondes(
    courante: ObservationData, precedente: ObservationData
) -> float:
    """Temps écoulé entre deux observations.

    Args:
        courante: observation la plus récente.
        precedente: observation antérieure du même aéronef.

    Returns:
        L'écart en secondes (négatif si les observations sont inversées).
    """
    return (courante.fetched_at - precedente.fetched_at).total_seconds()


def sont_comparables(
    courante: ObservationData, precedente: ObservationData | None
) -> bool:
    """Indique si deux observations peuvent être comparées par R3 à R5.

    Args:
        courante: observation la plus récente.
        precedente: observation précédente du même aéronef, ou None.

    Returns:
        True si les observations sont dans l'ordre, espacées de moins de
        15 minutes et si l'avion n'est pas au sol dans les deux.
    """
    if precedente is None:
        return False
    if not 0 < ecart_secondes(courante, precedente) < ECART_MAX_SECONDES:
        return False
    # Un avion qui roule au sol tourne et accélère normalement : les règles
    # de variation ne s'appliquent qu'en vol.
    return not (courante.on_ground and precedente.on_ground)
