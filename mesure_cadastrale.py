"""Mesures indicatives dessinées sur les fonds IGN du parcours professionnel."""
from hashlib import sha256

import folium
from folium.plugins import Draw
from pyproj import Geod
from shapely import orient_polygons
from shapely.errors import GEOSException
from shapely.geometry import GeometryCollection, mapping, shape
from shapely.ops import unary_union
import streamlit as st
from streamlit_folium import st_folium

from cadastre import adresses, parcelles_a_l_adresse
from plan_mesures import (COUCHE_PHOTO_AERIENNE, NOTE_MESURES, TITRE_MESURES, TRACE_PARCELLE,
                          TRACES_SURFACES_DIRECTES, couches_plan, details_mesures, legende_plan, reference_plan)
from recherche_bien import identifier_par_reference, libelle_parcelle
from session_calcul import cle_calcul

GEODE = Geod(ellps='WGS84')
WMTS = ('https://data.geopf.fr/wmts?SERVICE=WMTS&VERSION=1.0.0&REQUEST=GetTile'
        '&LAYER={couche}&STYLE=normal&TILEMATRIXSET=PM&FORMAT=image/{format_image}'
        '&TILEMATRIX={{z}}&TILEROW={{y}}&TILECOL={{x}}')
CONSIGNES_MESURE = {
    'P3': 'Tracez les surfaces secondaires à ciel ouvert rattachées au local, par exemple une aire de stockage '
          'extérieure. Pour le stationnement, utilisez les onglets PK1 ou PK2.',
    'PK1': 'Tracez les zones de stationnement couvertes rattachées au local. Si elles sont réparties sur plusieurs '
           'niveaux, vérifiez la surface totale à partir de vos plans.',
    'PK2': 'Tracez les zones de stationnement non couvertes rattachées au local. Vous pouvez dessiner plusieurs zones.',
}


def mesurer_dessins(dessins):
    polygones = []
    for dessin in dessins:
        polygone = shape(dessin['geometry'])
        if polygone.geom_type != 'Polygon' or polygone.is_empty or not polygone.is_valid:
            raise ValueError('Retracez les contours de manière à ce que leurs bords ne se croisent pas.')
        polygones.append(polygone)
    if not polygones:
        return 0.0, None
    emprise = orient_polygons(unary_union(polygones))
    surface, _ = GEODE.geometry_area_perimeter(emprise)
    return round(abs(surface), 2), mapping(emprise)


def surface_dessinee(dessins):
    return mesurer_dessins(dessins)[0]


def carte_ign(bornes):
    ouest, sud, est, nord = bornes
    carte = folium.Map(location=[(sud+nord)/2, (ouest+est)/2], tiles=None, max_zoom=20, control_scale=True)
    folium.TileLayer(WMTS.format(couche=COUCHE_PHOTO_AERIENNE, format_image='jpeg'), name='Photo aérienne IGN',
                     attr='IGN – Géoplateforme', max_native_zoom=19, max_zoom=20).add_to(carte)
    folium.TileLayer(WMTS.format(couche='GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2', format_image='png'), name='Plan IGN',
                     attr='IGN – Géoplateforme', max_native_zoom=19, max_zoom=20, show=False).add_to(carte)
    carte.fit_bounds([[sud, ouest], [nord, est]], padding=(40, 40), max_zoom=19)
    return carte


def ajouter_trace(carte, geometrie, trace):
    nom, couleur, fond = trace
    style = {'color': couleur, 'weight': 3, 'fillColor': fond or couleur, 'fillOpacity': .35 if fond else 0}
    folium.GeoJson(geometrie, name=nom, style_function=lambda _: style, tooltip=nom).add_to(carte)


def carte_mesure(parcelle, cle):
    carte = carte_ign(shape(parcelle['geometry']).bounds)
    ajouter_trace(carte, parcelle['geometry'], TRACE_PARCELLE)
    folium.LayerControl().add_to(carte)
    dessin = Draw(show_geometry_on_click=False, draw_options={
        'polyline': False, 'marker': False, 'circle': False, 'circlemarker': False,
        'polygon': {'allowIntersection': False}, 'rectangle': True,
    })
    cdn = 'https://cdn.jsdelivr.net/npm/leaflet-draw@1.0.4/dist/leaflet.draw'
    dessin.default_js = [('leaflet_draw_js', cdn + '.js')]
    dessin.default_css = [('leaflet_draw_css', cdn + '.css')]
    dessin.add_to(carte)
    resultat = st_folium(carte, key=cle, use_container_width=True, height=410,
                        returned_objects=['all_drawings'])
    try:
        return mesurer_dessins(resultat.get('all_drawings') or [])
    except (ValueError, KeyError, TypeError, GEOSException):
        st.warning('Le tracé ne forme pas un polygone valide. Supprimez-le ou corrigez-le sur la carte.')
        return 0.0, None


def afficher_plan_mesures(mesures, surfaces):
    plan = mesures.get('plan')
    if not plan:
        return
    with st.expander(TITRE_MESURES, expanded=True):
        st.caption(reference_plan(plan))
        traces = couches_plan(plan)
        zones = [shape(geometrie) for trace, geometrie in traces if trace != TRACE_PARCELLE]
        carte = carte_ign(GeometryCollection(zones).bounds)
        for trace, geometrie in traces:
            ajouter_trace(carte, geometrie, trace)
        folium.LayerControl().add_to(carte)
        st_folium(carte, key=cle_calcul('plan_mesures_resultat'), use_container_width=True, height=350, returned_objects=[])
        st.caption(legende_plan(plan))
        for libelle, texte in details_mesures(mesures, surfaces):
            st.markdown(f'**{libelle}** · {texte}')
        st.caption(NOTE_MESURES)


def reporter_surfaces(surfaces):
    st.session_state.update({cle_calcul('express_' + cle): valeur for cle, valeur in surfaces.items()})


def afficher_mesures(mode, reference, adresse, selection):
    with st.expander('Mesurer le local ou le stationnement sur la carte'):
        st.caption('Tracez le contour de la zone occupée. Le contour cadastral sert de repère. La mesure est indicative et doit être vérifiée avant déclaration.')
        adresse_courante = (mode, reference, adresse, selection)
        identifiant = sha256(repr(adresse_courante).encode()).hexdigest()[:16]
        cle = cle_calcul('mesure_cadastrale')
        if st.button('Charger la carte du bien', key=cle + '_charger'):
            st.session_state.pop(cle, None)
            try:
                if mode == 'Parcelle cadastrale':
                    parcelles = [item['parcelle'] for item in identifier_par_reference(reference)]
                else:
                    if not selection and len(adresse.strip()) < 6:
                        raise ValueError('Indiquez l’adresse complète du bien.')
                    choix_adresses = [selection] if selection else adresses(adresse)
                    if not choix_adresses:
                        raise ValueError('Adresse introuvable. Précisez la voie ou recherchez par référence cadastrale.')
                    parcelles = [
                        {**parcelle, 'adresse_carte': option['libelle']}
                        for option in choix_adresses[:3]
                        for parcelle in parcelles_a_l_adresse(option)
                    ]
                parcelles = [p for p in parcelles if (p.get('geometry') or {}).get('type') in {'Polygon', 'MultiPolygon'}]
                st.session_state[cle] = identifiant, parcelles
            except (ValueError, ConnectionError) as exc:
                st.warning(str(exc))

        cible, parcelles = st.session_state.get(cle, (None, []))
        if cible != identifiant:
            return
        if not parcelles:
            st.info('Aucun contour cadastral trouvé. Vérifiez la référence ou saisissez les surfaces ci-dessous.')
            return
        choix = st.selectbox('Parcelle à afficher', range(len(parcelles)), index=0 if len(parcelles) == 1 else None,
                             format_func=lambda i: ' · '.join(filter(None, (parcelles[i].get('adresse_carte'),
                                                                             libelle_parcelle(parcelles[i])))),
                             key=f'{cle}_{identifiant}_parcelle')
        if choix is None:
            return
        cle_carte = f'{cle}_{identifiant}_{choix}'
        local, *onglets_surfaces = st.tabs([
            'Emprise du local P1/P2',
            *(f'{code} · {trace[0]}' for code, trace in TRACES_SURFACES_DIRECTES.items()),
        ])
        with local:
            st.write('Tracez la partie du bâtiment occupée par le local. Utilisez les outils polygone ou rectangle à gauche de la carte.')
            emprise, trace_emprise = carte_mesure(parcelles[choix], cle_carte + '_local')
            niveaux = st.number_input('Nombre de niveaux occupés, rez-de-chaussée compris', min_value=1, value=1,
                                      key=cle_carte + '_niveaux')
            st.caption('La multiplication suppose une emprise identique à chaque niveau occupé. Si les niveaux diffèrent, vérifiez le total à partir des plans.')
            total = round(float(emprise) * niveaux, 2)
            if total > 0:
                st.metric('Surface à ventiler entre P1 et P2', f'{total:g} m²')
                st.caption(f'{emprise:g} m² d’emprise × {niveaux} niveau(x)')
                if total <= 1_000_000:
                    p1 = st.number_input('Part du total à affecter à P1 (m²)', min_value=0.0, max_value=total,
                                         value=None, step=0.01, key=f'{cle_carte}_p1_{total}')
                    if p1 is not None:
                        p2 = round(total - p1, 2)
                        st.write(f'P2 · Solde de la surface couverte : **{p2:g} m²**')
                        st.button('Reporter P1 et P2 dans l’estimation', key=cle_carte + '_report_local',
                                  on_click=reporter_surfaces, args=({'P1': p1, 'P2': p2},))
        mesures = {}
        traces = {}
        if 0 < total <= 1_000_000:
            mesures.update(surface_batie=total, emprise=float(emprise), niveaux=int(niveaux))
            traces['emprise'] = trace_emprise
        for code, onglet in zip(TRACES_SURFACES_DIRECTES, onglets_surfaces):
            with onglet:
                st.write(CONSIGNES_MESURE[code])
                cle_surface = code.lower()
                suffixe_carte = 'parking' if code == 'PK2' else cle_surface
                surface, trace = carte_mesure(parcelles[choix], f'{cle_carte}_{suffixe_carte}')
                if surface > 0:
                    st.metric(f'Surface mesurée en {code}', f'{surface:g} m²')
                if 0 < surface <= 1_000_000:
                    st.button(f'Reporter dans {code}', key=f'{cle_carte}_report_{cle_surface}',
                              on_click=reporter_surfaces, args=({code: surface},))
                    mesures[cle_surface] = float(surface)
                    traces[cle_surface] = trace
        if mesures:
            parcelle = {k: parcelles[choix].get(k) for k in ('insee', 'prefixe', 'section', 'numero', 'geometry')}
            mesures['plan'] = {'parcelle': parcelle, **traces}
        return mesures
