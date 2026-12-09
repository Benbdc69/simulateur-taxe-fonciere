"""Tracés et surfaces à présenter avec une estimation professionnelle."""

from identite_axens import BLEU_AXENS

TRACE_PARCELLE = 'Parcelle cadastrale', '#9B5812', None
TRACE_BATIMENT = 'Emprise du bâtiment', BLEU_AXENS, '#BED6E3'
TRACE_PARKING = 'Stationnement non couvert', '#21664E', '#B6DBC9'
TITRE_MESURES = 'Tracés des surfaces mesurées'
COUCHE_PHOTO_AERIENNE = 'ORTHOIMAGERY.ORTHOPHOTOS'
SOURCE_PHOTO_AERIENNE = 'Photographie aérienne © IGN – Géoplateforme'
NOTE_MESURES = 'Mesures indicatives sur la carte IGN. Pour chaque mesure, les zones qui se chevauchent sont comptées une seule fois.'


def couches_plan(plan):
    parcelle = plan.get('parcelle') or {}
    return [(trace, geometrie) for trace, geometrie in (
        (TRACE_PARCELLE, parcelle.get('geometry')),
        (TRACE_BATIMENT, plan.get('emprise')),
        (TRACE_PARKING, plan.get('pk2')),
    ) if geometrie]


def reference_plan(plan):
    parcelle = plan['parcelle']
    reference = ' '.join(str(parcelle[k]) for k in ('prefixe', 'section', 'numero') if parcelle.get(k))
    return f"Parcelle affichée lors de la mesure · {reference} · INSEE {parcelle.get('insee', '—')}"


def legende_plan(plan):
    couleurs = {TRACE_PARCELLE: 'Ocre', TRACE_BATIMENT: 'Bleu', TRACE_PARKING: 'Vert'}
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
    if plan.get('pk2'):
        details.append(('Stationnement non couvert', f"{format_surface(mesures['pk2'])} mesurés. "
                        f"Surface saisie en PK2 · {format_surface(surfaces.get('PK2', 0))}."))
    return details
