"""Plan vectoriel imprimable à partir des contours conservés dans le dossier."""

from math import floor, log10

from pyproj import CRS, Transformer
from reportlab.graphics.shapes import Drawing, Line, Path, Polygon, Rect, String
from reportlab.lib.colors import HexColor
from shapely import transform
from shapely.geometry import GeometryCollection, box, shape

from plan_mesures import TRACE_PARCELLE, couches_plan
from presentation_pdf import ENCRE, GRASSE, LIGNE, NORMALE


def _ajouter_contours(dessin, geometrie, position, contour, fond):
    if geometrie.is_empty or geometrie.geom_type in ('Point', 'MultiPoint'):
        return
    if geometrie.geom_type not in ('Polygon', 'LineString', 'LinearRing'):
        for element in geometrie.geoms:
            _ajouter_contours(dessin, element, position, contour, fond)
        return
    chemin = Path(strokeColor=HexColor(contour), strokeWidth=1.5,
                  fillColor=HexColor(fond) if fond else None,
                  strokeDashArray=None if fond else [5, 3])
    anneaux = (geometrie.exterior, *geometrie.interiors) if geometrie.geom_type == 'Polygon' else (geometrie,)
    for anneau in anneaux:
        depart, *points = anneau.coords
        chemin.moveTo(*position(*depart[:2]))
        for x, y, *_ in points:
            chemin.lineTo(*position(x, y))
        if anneau.is_ring:
            chemin.closePath()
    dessin.add(chemin)


def dessin_plan_mesures(plan, largeur):
    hauteur, pied = 252, 29
    formes = [(trace, shape(geom)) for trace, geom in couches_plan(plan)]
    centre = GeometryCollection([geom for trace, geom in formes if trace != TRACE_PARCELLE]).centroid
    crs_local = CRS.from_proj4(f'+proj=aeqd +lat_0={centre.y} +lon_0={centre.x} +datum=WGS84 +units=m')
    projecteur = Transformer.from_crs('EPSG:4326', crs_local, always_xy=True)
    traces = [(trace, transform(geom, projecteur.transform, interleaved=False)) for trace, geom in formes]
    bornes = GeometryCollection([geom for trace, geom in traces if trace != TRACE_PARCELLE]).bounds
    avec_parcelle = GeometryCollection([geom for _, geom in traces]).bounds
    interieur = hauteur - pied

    def ajustement(bornes):
        gauche, bas, droite, haut = bornes
        return min(largeur / max(droite - gauche, 1), interieur / max(haut - bas, 1))

    echelle = .76 * ajustement(bornes)
    echelle_parcelle = .86 * ajustement(avec_parcelle)
    if echelle_parcelle >= .55 * echelle:
        # Conserver le contour cadastral entier tant que les tracés restent lisibles.
        bornes, echelle = avec_parcelle, min(echelle, echelle_parcelle)
    gauche, bas, droite, haut = bornes
    cx, cy = (gauche + droite) / 2, (bas + haut) / 2

    def position(x, y):
        return (largeur / 2 + (x - cx) * echelle, pied + interieur / 2 + (y - cy) * echelle)

    dx, dy = (largeur / 2 - 2) / echelle, (interieur / 2 - 2) / echelle
    limite = box(cx - dx, cy - dy, cx + dx, cy + dy)
    dessin = Drawing(largeur, hauteur)
    dessin.add(Rect(0, pied, largeur, interieur, fillColor=HexColor('#F4F4ED'), strokeColor=LIGNE))
    for trace, geom in traces:
        _, contour, fond = trace
        if trace == TRACE_PARCELLE:
            geom = geom.boundary.intersection(limite)
        _ajouter_contours(dessin, geom, position, contour, fond)

    x, y = largeur - 20, hauteur - 36
    dessin.add(Polygon([x, y + 13, x - 4, y, x + 4, y], fillColor=ENCRE, strokeColor=None))
    dessin.add(String(x, y + 17, 'N', fontName=GRASSE, fontSize=8, fillColor=ENCRE, textAnchor='middle'))

    cible = largeur / 5 / echelle
    unite = 10 ** floor(log10(cible))
    distance = max(pas * unite for pas in (1, 2, 5) if pas * unite <= cible)
    fin = 10 + distance * echelle
    dessin.add(Line(10, 19, fin, 19, strokeColor=ENCRE))
    for x in (10, fin):
        dessin.add(Line(x, 16, x, 22, strokeColor=ENCRE))
    dessin.add(String((10 + fin) / 2, 5, f'{distance:g}'.replace('.', ',') + ' m',
                      fontName=NORMALE, fontSize=8, fillColor=ENCRE, textAnchor='middle'))
    return dessin
