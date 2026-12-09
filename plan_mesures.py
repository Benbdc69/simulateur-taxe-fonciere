"""Tracés et surfaces à présenter avec une estimation professionnelle."""

from identite_axens import BLEU_AXENS

TRACE_PARCELLE = 'Parcelle cadastrale', '#9B5812', None
TRACE_BATIMENT = 'Emprise du bâtiment', BLEU_AXENS, '#BED6E3'
TRACES_SURFACES_DIRECTES = {
    'P3': ('Surfaces secondaires non couvertes', '#68438A', '#E2D4EE'),
    'PK1': ('Stationnement couvert', '#A32950', '#F3CBDA'),
    'PK2': ('Stationnement non couvert', '#21664E', '#B6DBC9'),
}
TITRE_MESURES = 'Tracés des surfaces mesurées'
COUCHE_PHOTO_AERIENNE = 'ORTHOIMAGERY.ORTHOPHOTOS'
SOURCE_PHOTO_AERIENNE = 'Photographie aérienne © IGN – Géoplateforme'
NOTE_MESURES = 'Mesures indicatives sur la carte IGN. Pour chaque mesure, les zones qui se chevauchent sont comptées une seule fois.'


def couches_plan(plan):
    parcelle = plan.get('parcelle') or {}
    couches = [
        (TRACE_PARCELLE, parcelle.get('geometry')),
        (TRACE_BATIMENT, plan.get('emprise')),
    ]
    couches.extend((trace, plan.get(code.lower())) for code, trace in TRACES_SURFACES_DIRECTES.items())
    return [(trace, geometrie) for trace, geometrie in couches if geometrie]


def reference_plan(plan):
    parcelle = plan['parcelle']
    reference = ' '.join(str(parcelle[k]) for k in ('prefixe', 'section', 'numero') if parcelle.get(k))
    return f"Parcelle affichée lors de la mesure · {reference} · INSEE {parcelle.get('insee', '—')}"


def legende_plan(plan):
    couleurs = {TRACE_PARCELLE: 'Ocre', TRACE_BATIMENT: 'Bleu',
                TRACES_SURFACES_DIRECTES['P3']: 'Violet', TRACES_SURFACES_DIRECTES['PK1']: 'Rose',
                TRACES_SURFACES_DIRECTES['PK2']: 'Vert'}
    return '  ·  '.join(f'{couleurs[trace]} – {trace[0].lower()}' for trace, _ in couches_plan(plan))


def details_mesures(mesures, surfaces):
    def format_surface(valeur):
        return f'{valeur:,.2f}'.replace(',', ' ').replace('.', ',') + ' m²'

    plan = mesures['plan']
    details = []
    if plan.get('emprise'):
        niveaux = mesures['niveaux']
        quantite = f'{niveaux} niveau' if niveaux == 1 else f'{niveaux} niveaux'
        texte = (f"{format_surface(mesures['emprise'])} d’emprise × {quantite} "
                 f"= {format_surface(mesures['surface_batie'])} de surface bâtie mesurée.")
        if niveaux > 1:
            texte += ' Le calcul suppose une emprise identique à chaque niveau.'
        details.append(('Bâtiment', texte))
        p1, p2 = surfaces.get('P1', 0), surfaces.get('P2', 0)
        if p1 or p2:
            details.append(('Surfaces saisies', f'P1 · {format_surface(p1)}   /   P2 · {format_surface(p2)}'))
        else:
            details.append(('Ventilation', 'P1 et P2 à renseigner.'))
    for code, (libelle, _, _) in TRACES_SURFACES_DIRECTES.items():
        cle = code.lower()
        if plan.get(cle):
            details.append((libelle, f'{format_surface(mesures[cle])} mesurés. '
                            f'Surface saisie en {code} · {format_surface(surfaces.get(code, 0))}.'))
    return details
