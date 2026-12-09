"""Plan imprimable des mesures, avec fond photographique IGN si disponible."""

from io import BytesIO
from math import floor, log10

from PIL import Image as ImagePIL
from pyproj import Geod, Transformer
from reportlab.graphics.shapes import Drawing, Image, Line, Path, Polygon, Rect, String
from reportlab.lib.colors import HexColor
import requests
from shapely import transform
from shapely.geometry import GeometryCollection, box, shape

from plan_mesures import COUCHE_PHOTO_AERIENNE, TRACE_PARCELLE, couches_plan
from presentation_pdf import ENCRE, GRASSE, LIGNE, NORMALE

HAUTEUR = 252
PIED = 29
HAUTEUR_CARTE = HAUTEUR - PIED
PROJECTION = 'EPSG:3857'
VERS_CARTE = Transformer.from_crs('EPSG:4326', PROJECTION, always_xy=True)
VERS_GPS = Transformer.from_crs(PROJECTION, 'EPSG:4326', always_xy=True)
GEODE = Geod(ellps='WGS84')


def _ajouter_contours(dessin, geometrie, position, contour, fond, sur_photo):
    if geometrie.is_empty or geometrie.geom_type in ('Point', 'MultiPoint'):
        return
    if geometrie.geom_type not in ('Polygon', 'LineString', 'LinearRing'):
        for element in geometrie.geoms:
            _ajouter_contours(dessin, element, position, contour, fond, sur_photo)
        return
    chemin = Path(strokeColor=HexColor(contour), strokeWidth=1.5,
                  fillColor=HexColor(fond) if fond else None,
                  fillOpacity=.25 if sur_photo else 1,
                  strokeDashArray=None if fond else [5, 3])
    anneaux = (geometrie.exterior, *geometrie.interiors) if geometrie.geom_type == 'Polygon' else (geometrie,)
    for anneau in anneaux:
        depart, *points = anneau.coords
        chemin.moveTo(*position(*depart[:2]))
        for x, y, *_ in points:
            chemin.lineTo(*position(x, y))
        if anneau.is_ring:
            chemin.closePath()
    if sur_photo:
        halo = chemin.copy()
        halo.strokeColor = HexColor('#FFFFFF')
        halo.strokeWidth = 3.5
        halo.fillColor = None
        dessin.add(halo)
    dessin.add(chemin)


def _cadrage(plan, largeur):
    traces = [(trace, transform(shape(geom), VERS_CARTE.transform, interleaved=False))
              for trace, geom in couches_plan(plan)]
    bornes = GeometryCollection([geom for trace, geom in traces if trace != TRACE_PARCELLE]).bounds
    avec_parcelle = GeometryCollection([geom for _, geom in traces]).bounds

    def ajustement(bornes):
        gauche, bas, droite, haut = bornes
        return min(largeur / max(droite - gauche, 1), HAUTEUR_CARTE / max(haut - bas, 1))

    echelle = .76 * ajustement(bornes)
    echelle_parcelle = .86 * ajustement(avec_parcelle)
    if echelle_parcelle >= .55 * echelle:
        # Conserver le contour cadastral entier tant que les tracés restent lisibles.
        bornes, echelle = avec_parcelle, min(echelle, echelle_parcelle)
    gauche, bas, droite, haut = bornes
    cx, cy = (gauche + droite) / 2, (bas + haut) / 2
    dx, dy = largeur / 2 / echelle, HAUTEUR_CARTE / 2 / echelle
    return traces, (cx - dx, cy - dy, cx + dx, cy + dy)


def charger_photo_aerienne(plan, largeur):
    """Prend une image du même cadre et de la même couche que ceux du rapport."""
    _, bbox = _cadrage(plan, largeur)
    taille = (round(largeur * 2.5), round(HAUTEUR_CARTE * 2.5))
    params = {
        'SERVICE': 'WMS', 'VERSION': '1.3.0', 'REQUEST': 'GetMap',
        'LAYERS': COUCHE_PHOTO_AERIENNE, 'STYLES': '', 'FORMAT': 'image/jpeg', 'CRS': PROJECTION,
        'BBOX': ','.join(map(str, bbox)), 'WIDTH': taille[0], 'HEIGHT': taille[1],
    }
    try:
        response = requests.get('https://data.geopf.fr/wms-r', params=params, timeout=(2, 4))
        response.raise_for_status()
        with ImagePIL.open(BytesIO(response.content), formats=('JPEG',)) as image:
            if image.size != taille:
                return None
            image.load()
        return response.content
    except (requests.RequestException, OSError, ImagePIL.DecompressionBombError):
        return None


def dessin_plan_mesures(plan, largeur, photo=None):
    traces, (gauche, bas, droite, haut) = _cadrage(plan, largeur)
    echelle = largeur / (droite - gauche)

    def position(x, y):
        return ((x - gauche) * echelle, PIED + (y - bas) * echelle)

    marge = 2 / echelle
    limite = box(gauche + marge, bas + marge, droite - marge, haut - marge)
    dessin = Drawing(largeur, HAUTEUR)
    dessin.add(Rect(0, PIED, largeur, HAUTEUR_CARTE, fillColor=HexColor('#F4F4ED'), strokeColor=LIGNE))
    if photo:
        dessin.add(Image(0, PIED, largeur, HAUTEUR_CARTE, ImagePIL.open(BytesIO(photo))))
    for trace, geom in traces:
        _, contour, fond = trace
        if trace == TRACE_PARCELLE:
            geom = geom.boundary.intersection(limite)
        _ajouter_contours(dessin, geom, position, contour, fond, bool(photo))

    x, y = largeur - 20, HAUTEUR - 36
    if photo:
        dessin.add(Rect(x - 9, y - 4, 18, 30, fillColor=HexColor('#FFFFFF'), strokeColor=None))
    dessin.add(Polygon([x, y + 13, x - 4, y, x + 4, y], fillColor=ENCRE, strokeColor=None))
    dessin.add(String(x, y + 17, 'N', fontName=GRASSE, fontSize=8, fillColor=ENCRE, textAnchor='middle'))

    milieu = (bas + haut) / 2
    lon1, lat1 = VERS_GPS.transform(gauche, milieu)
    lon2, lat2 = VERS_GPS.transform(droite, milieu)
    _, _, largeur_au_sol = GEODE.inv(lon1, lat1, lon2, lat2)
    cible = largeur_au_sol / 5
    unite = 10 ** floor(log10(cible))
    distance = max(pas * unite for pas in (1, 2, 5) if pas * unite <= cible)
    fin = 10 + distance * largeur / largeur_au_sol
    dessin.add(Line(10, 19, fin, 19, strokeColor=ENCRE))
    for x in (10, fin):
        dessin.add(Line(x, 16, x, 22, strokeColor=ENCRE))
    dessin.add(String((10 + fin) / 2, 5, f'{distance:g}'.replace('.', ',') + ' m',
                      fontName=NORMALE, fontSize=8, fillColor=ENCRE, textAnchor='middle'))
    return dessin
