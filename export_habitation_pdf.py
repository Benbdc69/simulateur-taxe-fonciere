"""Export PDF Axens - Habitation H1/H2 (ne modifie pas export_pdf professionnel)."""
from io import BytesIO
from dependances_habitation import MODES
from referentiel_formulaires import PIECES_HABITATION, SURFACES_DEP_H1
from presentation_pdf import ENCRE, GRASSE, GRIS, LIGNE, MARGE_HAUTE, NORMALE, PALE
from presentation_pdf import habiller_rapport, styles_rapport, synthese_pdf
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

def eur(x):return f'{float(x):,.2f}'.replace(',',' ').replace('.',',')+' €'
def ph(x):return escape(str(x))

def generer_pdf_habitation(d):
    out=BytesIO()
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=1.7*cm, rightMargin=1.7*cm,
                            topMargin=MARGE_HAUTE, bottomMargin=1.7*cm,
                            title='Estimation de taxe foncière - habitation', author='Axens')
    st = styles_rapport()
    st.add(ParagraphStyle(name='AxTitleH',parent=st['Title'],fontSize=19,leading=23,textColor=ENCRE,spaceAfter=12))
    st.add(ParagraphStyle(name='AxHeadH',parent=st['Heading2'],fontSize=11,leading=14,spaceBefore=13,spaceAfter=8,textColor=ENCRE))
    st.add(ParagraphStyle(name='AxTinyH',parent=st['Normal'],fontSize=8,leading=11,textColor=GRIS))
    st.add(ParagraphStyle(name='AxNormalH',parent=st['Normal'],fontSize=9,leading=13))
    selected=int(d.get('serie_selectionnee',0))
    chosen=d['tarifs'][min(max(selected,0),len(d['tarifs'])-1)]
    rates=d.get('taux',{})
    LIBELLES={'commune':'Commune','syndicat':'Syndicat','epci':'Intercommunalité','taxes_speciales':'Taxes spéciales / TSE','gemapi':'GEMAPI','teom':'TEOM'}
    frais = d.get('frais')
    distinctes = d.get('dependances_distinctes', [])
    bien_complet = bool(distinctes) and 'total_bien' in chosen
    lignes = [(LIBELLES.get(cle, cle), chosen['base_tf'], (rates.get(cle) or {}).get('taux'), montant)
              for cle, montant in chosen.get('montants', {}).items()]
    if bien_complet:
        lignes.append(('Dépendances évaluées séparément', sum(dep['base_tf'] for dep in distinctes),
                       None, sum(dep['total'] for dep in distinctes)))
    parcelle = d.get('parcelle') or {}
    reference = f"Commune INSEE {d['code_insee']}"
    if parcelle:
        reference += f" · Parcelle {parcelle.get('prefixe', '')} {parcelle.get('section', '')} {parcelle.get('numero', '')}"
    story = synthese_pdf(
        d['annee'], d['nature'], d['adresse'], reference,
        f"Catégorie {d['categorie']} · Série {chosen['serie']}" +
        (f" · Origine {chosen['origine']}" if chosen.get('origine') else ''),
        lignes, chosen['total_bien'] if bien_complet else chosen.get('total'), frais, chosen.get('vl_annee'),
        'Le tableau couvre le logement et ses dépendances rattachées. Certaines dépendances distinctes restent hors estimation.'
        if distinctes and not bien_complet else 'Estimation sous réserve du classement, des taux et du zonage TEOM.',
    )
    story.extend([PageBreak(), Paragraph('Annexe — détail du calcul', st['AxTitleH'])])
    fields=[('Adresse',d['adresse']),('Commune (INSEE)',d['code_insee']),('Nature',d['nature']),
            ('Catégorie cadastrale',d['categorie']),('Année d’imposition',d['annee']),
            ('Surface principale déclarée',str(d.get('surface_reelle','?'))+' m²'),
            ('Surface pondérée principale',str(d['surfaces']['surface_ponderee'])+' m²'),
            ('Terrasse déclarée',str(d.get('terrasse_reelle',0))+' m²'),
            ('Dépendances déclarées',str(d.get('autres_dependances',0))+' m²')]
    if d.get('parcelle'):
        parcelle=d['parcelle']
        fields.append(('Référence cadastrale', f"{parcelle['insee']} / {parcelle['prefixe']} / {parcelle['section']} / {parcelle['numero']}"))
    for k,v in fields:
        story.append(Paragraph(f'<b>{ph(k)} :</b> {ph(v)}',st['AxNormalH']))
        story.append(Spacer(1,3))
    if d.get('h2'):
        from dossier_habitation import H2_PIECES
        story.append(Paragraph('Consistance et confort déclarés au H2',st['AxHeadH']))
        for key,value in d['h2']['pieces'].items():
            story.append(Paragraph(ph(H2_PIECES[key])+ ' : '+ph(value),st['AxNormalH']))
        for key,label in [('chauffage','Chauffage'),('escalier_service','Escalier de service'),('partie_professionnelle','Partie professionnelle'),('declaration_6660','Déclaration 6660-REV souscrite')]:
            story.append(Paragraph(ph(label)+' : '+('oui' if d['h2'].get(key) else 'non'),st['AxNormalH']))
    if d.get('h1'):
        h1=d['h1']
        story.append(Paragraph('Description de la maison — H1, cadres 41 à 43',st['AxHeadH']))
        for cle,valeur in h1['pieces'].items():
            story.append(Paragraph(ph(PIECES_HABITATION[cle])+' : '+ph(valeur),st['AxNormalH']))
        for titre,valeur in [('Gros murs',', '.join(h1.get('materiaux_murs',[])) or 'non renseignés'),
                             ('Toitures',', '.join(h1.get('materiaux_toitures',[])) or 'non renseignées'),
                             ('Année de construction',h1.get('annee_construction') or 'non renseignée'),
                             ('Niveaux habitables (RDC compris, greniers exclus)',h1.get('niveaux_habitables') or 'non renseignés'),
                             ('Partie professionnelle','oui' if h1.get('partie_professionnelle') else 'non'),
                             ('Déclaration 6660-REV','oui' if h1.get('declaration_6660') else 'non')]:
            story.append(Paragraph(ph(titre)+' : '+ph(valeur),st['AxNormalH']))
        for element in d['surfaces'].get('detail_elements_incorpores',[]):
            story.append(Paragraph(ph(element['designation'])+' : '+ph(element['surface'])+' m² x '+ph(element['coefficient'])+' soit '+ph(element['surface_ponderee'])+' m² pondérés.',st['AxNormalH']))
        story.append(Paragraph('Emprises au sol — cadre 6 (descriptives, non ajoutées aux surfaces fiscales)',st['AxHeadH']))
        for cle,titre in [('maison','Maison'),('dependances','Dépendances'),('terrains','Cours, voies, jardins et terrains attenants')]:
            valeur=h1.get('emprises',{}).get(cle)
            story.append(Paragraph(ph(titre)+' : '+(ph(valeur)+' m²' if valeur is not None else 'non renseigné'),st['AxNormalH']))
    story.append(Paragraph('Paramètres de revalorisation',st['AxHeadH']))
    fac=d['facteur']
    for title,val in [('Actualisation départementale 1980',fac['actualisation_1980']),
                      ('Revalorisation nationale cumulée',fac['revalorisation_nationale']),
                      ('Coefficient de conversion global',fac['coefficient_cumule'])]:
        story.append(Paragraph(f'{ph(title)} : <b>{float(val):.6f}</b>',st['AxNormalH']))
    story.append(Paragraph('Valeurs locatives et cotisations estimées',st['AxHeadH']))
    h=Table([[Paragraph('<b>Série</b>',st['AxNormalH']),Paragraph('<b>Tarif 1970/m²</b>',st['AxNormalH']),
              Paragraph('<b>VL 1970</b>',st['AxNormalH']),Paragraph('<b>VL année</b>',st['AxNormalH']),
              Paragraph('<b>Base TFPB</b>',st['AxNormalH']),Paragraph('<b>Sous-total*</b>',st['AxNormalH'])]]+
          [[Paragraph(ph(x['serie'])+' / '+ph(x.get('origine') or '—') + (f"<br/>Chauffage : {x['pieces_chauffage_scenario']} pièces retenues" if 'pieces_chauffage_scenario' in x else ''),st['AxTinyH']),eur(x['tarif_1970']),eur(x['vl_1970']),
            eur(x.get('vl_annee',0)),eur(x.get('base_tf',0)),eur(x['total']) if 'total' in x else 'Non calculé']
           for x in d['tarifs'][:16]],colWidths=[2.65*cm,2.45*cm,2.45*cm,2.45*cm,2.45*cm,3.0*cm],repeatRows=1,hAlign='LEFT')
    h.setStyle(TableStyle([('FONTNAME',(0,0),(-1,-1),NORMALE),
                              ('BACKGROUND',(0,0),(-1,0),PALE),('TEXTCOLOR',(0,0),(-1,0),ENCRE),
                          ('GRID',(0,0),(-1,-1),0.35,LIGNE),('VALIGN',(0,0),(-1,-1),'MIDDLE'),
                          ('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,PALE]),
                          ('FONTSIZE',(0,1),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),8),('TOPPADDING',(0,0),(-1,-1),8)]))
    story.append(h)
    story.append(Spacer(1,12))
    if chosen.get('montants'):
        detail=[[Paragraph('<b>Composante</b>',st['AxNormalH']),Paragraph('<b>Montant</b>',st['AxNormalH']),Paragraph('<b>Millésime taux</b>',st['AxNormalH'])]]
        for key,value in chosen['montants'].items():
            obj=rates.get(key) or {}
            detail.append([ph(LIBELLES.get(key,key)),eur(value),str(obj.get('annee_source','—'))])
        detail.append(['TOTAL LOGEMENT ET RATTACHÉES',eur(chosen['total']),'*'])
        t=Table(detail,colWidths=[8.0*cm,4.5*cm,4.0*cm],repeatRows=1,hAlign='LEFT')
        t.setStyle(TableStyle([('FONTNAME',(0,0),(-1,-1),NORMALE),
                              ('BACKGROUND',(0,0),(-1,0),PALE),('GRID',(0,0),(-1,-1),0.3,LIGNE),
                              ('FONTNAME',(0,-1),(-1,-1),GRASSE),('TEXTCOLOR',(0,-1),(-1,-1),ENCRE),
                              ('FONTSIZE',(0,0),(-1,-1),9),('BOTTOMPADDING',(0,0),(-1,-1),6)]))
        story.append(KeepTogether([Paragraph('Détail du scénario sélectionné : série '+ph(chosen['serie']),st['AxHeadH']), t]))
    comparables = [x for x in d['tarifs'] if x.get('categorie', d['categorie']) == chosen.get('categorie', d['categorie'])
                   and x.get('pieces_chauffage_scenario') == chosen.get('pieces_chauffage_scenario')]
    if len({(x['serie'], x.get('origine')) for x in comparables}) > 1:
        cle = 'total' if all('total' in x for x in comparables) else 'base_tf'
        label = 'cotisations hors frais et exonérations' if cle == 'total' else 'bases TFPB, cotisations indisponibles'
        valeurs = [x[cle] for x in comparables]
        story.append(Paragraph('Fourchette des séries de la catégorie '+ph(d['categorie'])+' : '+eur(min(valeurs))+' à '+eur(max(valeurs))+' ('+ph(label)+', pour le chauffage retenu).',st['AxNormalH']))
    if d.get('dependances'):
        story.append(Paragraph('Dépendances déclarées — cadre 5 '+('H1' if d.get('h1') else 'H2'),st['AxHeadH']))
        for dependance in d['dependances']:
            description = (ph(dependance['designation'])+' ; lot : '+ph(dependance.get('lot') or 'non précisé')
                +' ; situation : '+ph(dependance.get('situation') or 'non précisée')
                +' ; surface : '+ph(dependance['surface'])+' m² ; '+ph(MODES[dependance['mode']]))
            if dependance.get('batiment') or dependance.get('etage_description'):
                description += ' ; bâtiment : '+ph(dependance.get('batiment') or 'non précisé')+' ; étage : '+ph(dependance.get('etage_description') or 'non précisé')
            if dependance.get('composition'):
                description += ' ; surfaces H1 : '+', '.join(ph(SURFACES_DEP_H1[k])+' '+ph(v['surface'])+' m²'+(' x '+ph(v['coefficient']) if dependance['mode']=='incorporee' else '') for k,v in dependance['composition'].items() if v['surface'])
                description += ' ; murs : '+ph(', '.join(dependance.get('materiaux_murs',[])) or 'non renseignés')+' ; toiture : '+ph(', '.join(dependance.get('materiaux_toitures',[])) or 'non renseignée')
                description += ' ; entretien : '+ph(dependance.get('etat_entretien') or 'non renseigné')+' ; agrément : '+ph(dependance.get('nature_agrement') or 'non renseigné')
            if dependance['mode']=='incorporee' and dependance.get('composition'):
                description += ' ; surface pondérée rattachée : '+ph(dependance['surface_ponderee'])+' m² (coefficients par composante).'
            elif dependance['mode']=='incorporee':
                description += (' ; pondération : '+ph(dependance['coefficient'])+' ; surface rattachée avant correctifs : '
                    +ph(dependance['surface_ponderee'])+' m² ; équivalences de confort : '+ph(dependance['equivalence_confort'])+' m². Tarif du logement appliqué après le correctif d’ensemble.')
            story.append(Paragraph(description,st['AxNormalH']))
        for dependance in d.get('dependances_distinctes', []):
            texte = ph(dependance['designation'])+' : '
            if 'total' in dependance:
                texte += 'base imposable distincte '+eur(dependance['base_tf'])+' ; cotisations '+eur(dependance['total'])+' ; mêmes taux que le logement confirmés pour la dépendance.'
            else:
                if dependance.get('base_tf') is not None:
                    texte += 'base déclarée '+eur(dependance['base_tf'])+' ; '
                texte += 'évaluation distincte non chiffrée : base de l’année et taux/zonage à documenter. Non incluse dans les montants du logement.'
            story.append(Paragraph(texte,st['AxNormalH']))
        if d.get('dependances_distinctes') and 'total_bien' in chosen:
            story.append(Paragraph('<b>Total estimé du bien, dépendances distinctes comprises : '+eur(chosen['total_bien'])+'</b> (hors frais et exonérations).',st['AxNormalH']))
    frais = d.get('frais')
    if frais:
        story.append(Paragraph('Frais de gestion · '+ph(d.get('perimetre_frais', '')), st['AxHeadH']))
        for cle, calcul in frais.get('lignes', {}).items():
            story.append(Paragraph(f"{ph(LIBELLES.get(cle, cle))} · {calcul['taux']} % · "
                                   f"{eur(calcul['montant'])}", st['AxNormalH']))
        libelle = 'Frais calculables' if frais['total'] is None else 'Frais de gestion estimés'
        story.append(Paragraph(f"{libelle} : {eur(frais['frais'])} (CGI, article 1641).", st['AxNormalH']))
        if frais['total'] is not None:
            story.append(Paragraph(f"<b>Total estimé avec frais : {eur(frais['total'])}</b>.", st['AxNormalH']))
        if frais['teom']:
            story.append(Paragraph(f"Taux de frais appliqué à la TEOM : {frais['teom']} %.", st['AxNormalH']))
        if frais['note']:
            story.append(Paragraph(ph(frais['note']), st['AxNormalH']))
    if d.get('terrasse_reelle',0) and d['surfaces'].get('detail_terrasse'):
        terrasse=d['surfaces']['detail_terrasse']
        story.append(Paragraph('Terrasse intégrée au logement : '+ph(terrasse['surface_declaree'])+' m² déclarés ; '+ph(terrasse['surface_reelle_retenue'])+' m² réels retenus x '+ph(terrasse['coefficient'])+' = '+ph(terrasse['surface_ponderee'])+' m² pondérés après arrondi inférieur, avant correctif d’ensemble. Coefficient à confirmer sur la fiche cadastrale. Référence : articles 324 M/N, brochure DGFiP IDL 2025 p. 23.',st['AxNormalH']))
    story.append(Paragraph('Périmètre et réserves',st['AxHeadH']))
    notes=list(d.get('reserves_h2', []))
    if any('total' not in x for x in d.get('dependances_distinctes', [])):
        notes.append('Estimation partielle : les dépendances évaluées distinctement non chiffrées ne sont pas incluses. Le montant du logement n’est pas le total du bien.')
    if any(x['mode']=='incorporee' for x in d.get('dependances', [])):
        notes.append('Les dépendances rattachées sont pondérées avec les coefficients renseignés, avant le correctif d’ensemble du logement et le même tarif. Rattachement et pondération à confirmer sur la fiche cadastrale.')
    if 'pieces_chauffage_scenario' in chosen:
        pieces = chosen['pieces_chauffage_scenario']
        notes.append(f'Majoration chauffage : {pieces} x 2 m² = +{2 * pieces} m² ajoutés à la surface nette. '
                     'Le décompte reprend les pièces du cadre 41 A, salles d’eau incluses et autres annexes intérieures exclues.')
    if not d.get('categorie_confirmee'):
        notes.append('Catégorie choisie à titre indicatif avec l’aide au classement : elle ne constitue pas un classement confirmé par l’administration. À vérifier sur la fiche cadastrale.')
    if d.get('categorie_inconnue'):
        notes.append('Catégorie cadastrale inconnue : ce rapport détaille un scénario exploratoire sélectionné, et ne confirme pas le classement du logement. D’autres catégories peuvent être disponibles dans le simulateur.')
    if len({(x['serie'],x.get('origine')) for x in d['tarifs']})>1:notes.append('Plusieurs séries de tarifs : la série exacte du local doit être confirmée dans la fiche cadastrale.')
    if d['surfaces'].get('dependances_a_evaluer_separement'):
        notes.append('Des surfaces de dépendances anciennement regroupées restent hors calcul : préciser leur rattachement ou leur évaluation distincte au cadre 5.')
    if not d.get('taux_complets'):notes.append('Une ou plusieurs composantes fiscales ne sont pas documentées. Aucun total complet n’est affiché.')
    anciens=[f"{k} ({v['annee_source']})" for k,v in rates.items() if v and int(v.get('annee_source',d['annee']))<d['annee']]
    if anciens:notes.append('Taux antérieurs repris à titre indicatif : '+', '.join(anciens)+'.')
    if rates.get('teom') and not rates['teom'].get('zonage_confirme'):
        notes.append('Le zonage TEOM n’est pas confirmé pour cette adresse ; la cotisation correspondante reste à vérifier.')
    notes.append('* Cotisations hors frais de gestion, exonérations/dégrèvements personnels et autres taxes annexes spécifiques. Valeurs arrondies ; taux antérieurs éventuels.')
    notes.append('Surface réelle déclarée par l’utilisateur ; une surface habitable ou Carrez peut différer de la surface cadastrale mesurée au sol.')
    for n in notes:story.append(Paragraph('• '+ph(n),st['AxTinyH']))
    # Les références documentaires sont regroupées à la fin de l'annexe de contrôle.
    # Cela évite une page supplémentaire contenant seulement les sources.
    # Annexe explicative conservée dans le PDF uniquement.
    # Toutes les valeurs fiscales chiffrées proviennent du scénario d'origine.
    story.append(Paragraph('Décomposition du calcul',st['AxHeadH']))
    story.append(Paragraph('Habitation H1/H2 - décomposition des surfaces, de la valeur locative et de la cotisation.',st['AxTinyH']))
    sp=d['surfaces']
    story.append(Paragraph('1. Surface pondérée cadastrale',st['AxHeadH']))
    tr=sp.get('detail_comparative') or {}
    if tr:
        formula=(f"{float(tr['tranche_haute_m2']):g} m² x {float(tr['importance']):.3f}"
                 f" + {float(tr['tranche_moyenne_m2']):g} m² x {float(tr['coeff_moyen']):.2f}"
                 f" + {float(tr['tranche_basse_m2']):g} m² x {float(tr['coeff_bas']):.2f}"
                 f" = {float(tr['total_non_arrondi']):.2f} m² avant arrondi.")
        story.append(Paragraph('Surface comparative (catégorie '+ph(d['categorie'])+', '+ph(d['nature'])+') : '+ph(formula),st['AxNormalH']))
    story.append(Paragraph('Surface comparative retenue : <b>'+ph(sp.get('comparative','?'))+' m²</b>.',st['AxNormalH']))
    if sp.get('nature')=='M':
        story.append(Paragraph('Dépendances rattachées (pondérées) : '+ph(sp.get('annexes_ponderees',0))+' m² ; terrasse (pondérée) : '+ph(sp.get('terrasse_ponderee',0))+' m².',st['AxNormalH']))
    else:
        story.append(Paragraph('Terrasse déclarée : '+ph(d.get('terrasse_reelle',0))+' m² ; autres dépendances : '+ph(d.get('autres_dependances',0))+' m². Terrasse intégrée après pondération ; seules les dépendances évaluées distinctement restent hors de la surface du logement.',st['AxNormalH']))
    corr=sp.get('detail_correctifs') or {}
    if corr:
        story.append(Paragraph('Correctifs : entretien '+ph(corr.get('entretien'))+' (x '+ph(corr.get('coef_entretien'))+'), situation générale '+ph(corr.get('situation_generale'))+' ('+ph(corr.get('correctif_situation_generale'))+'), situation particulière '+ph(corr.get('situation_particuliere'))+' ('+ph(corr.get('correctif_situation_particuliere'))+'), étage/ascenseur ('+ph(corr.get('correctif_ascenseur'))+').',st['AxNormalH']))
    if sp.get('nature') == 'A' and corr.get('niveau_local') is not None:
        story.append(Paragraph('Article 324 S : niveau retenu '+ph(corr['niveau_local'])+' (entresol compté pour un étage) ; ascenseur de l’immeuble desservant l’étage : '+('oui' if corr.get('ascenseur_immeuble') else 'non')+' ; correctif '+f"{float(sp['correctif_ascenseur']):+.2f}"+' appliqué à la partie principale uniquement. Ce correctif ne correspond pas à un ascenseur privatif intérieur ni à des m² d’équipement.',st['AxNormalH']))
    if sp.get('dependances_ponderees'):
        story.append(Paragraph('Dépendances rattachées détaillées : +'+ph(sp['dependances_ponderees'])+' m² pondérés avant correctif d’ensemble (sans double comptage dans les surfaces principales).',st['AxNormalH']))
    net=sp.get('detail_surface_nette') or {}
    if net.get('mode')=='separe':
        story.append(Paragraph('Partie principale : '+ph(sp['comparative'])+' x '+ph(sp['correctif'])+' = '+ph(net['principal_brut'])+' soit '+ph(net['principal_net'])+' m² nets. Éléments secondaires : '+ph(net['secondaires_ponderes'])+' x '+ph(net['coefficient_secondaires'])+' = '+ph(net['secondaires_brut'])+' soit '+ph(net['secondaires_net'])+' m² nets, sans correctif d’ascenseur. Somme des deux groupes arrondis séparément : <b>'+ph(sp['surface_nette'])+' m²</b>.',st['AxNormalH']))
    else:
        story.append(Paragraph('Coefficient global appliqué : <b>'+ph(sp.get('correctif','?'))+'</b> ; surface nette : <b>'+ph(sp.get('surface_nette','?'))+' m²</b>.',st['AxNormalH']))

    eq=sp.get('detail_confort') or {}
    if eq:
        eq_rows=[[Paragraph('<b>Équipement</b>',st['AxTinyH']),Paragraph('<b>Équivalence (m²)</b>',st['AxTinyH'])]]
        for libelle,val in eq.items():
            if val:
                eq_rows.append([ph(libelle),str(val)])
        eq_rows.append(['TOTAL ÉQUIPEMENTS',str(sp.get('equivalence_confort',0))])
        eq_table=Table(eq_rows,colWidths=[12*cm,4*cm],repeatRows=1,hAlign='LEFT')
        eq_table.setStyle(TableStyle([('FONTNAME',(0,0),(-1,-1),NORMALE),
                              ('BACKGROUND',(0,0),(-1,0),PALE),
                                      ('GRID',(0,0),(-1,-1),.3,LIGNE),
                                      ('ALIGN',(1,1),(1,-1),'RIGHT'),
                                      ('FONTNAME',(0,-1),(-1,-1),GRASSE),
                                      ('FONTSIZE',(0,0),(-1,-1),8),
                                      ('TOPPADDING',(0,0),(-1,-1),5),
                                      ('BOTTOMPADDING',(0,0),(-1,-1),5)]))
        story.append(KeepTogether([Paragraph('Équivalences superficielles des équipements',st['AxHeadH']), eq_table]))
    else:
        story.append(Paragraph('Équivalences d’équipements retenues : '+ph(sp.get('equivalence_confort',0))+' m² (détail indisponible dans le dossier).',st['AxNormalH']))
    story.append(Spacer(1,8))
    story.append(Paragraph('<b>Surface pondérée totale = surface nette '+ph(sp.get('surface_nette','?'))+' m² + équipements '+ph(sp.get('equivalence_confort','?'))+' m² = '+ph(sp.get('surface_ponderee','?'))+' m².</b>',st['AxNormalH']))
    story.append(Paragraph('2. Tarif cadastral et valeur locative',st['AxHeadH']))
    story.append(Paragraph('Série tarifaire sélectionnée : <b>'+ph(chosen.get('serie','?'))+'</b> ; origine : '+ph(chosen.get('origine') or 'non précisée')+' ; catégorie : '+ph(d['categorie'])+'.',st['AxNormalH']))
    story.append(Paragraph('VL 1970 = surface pondérée '+ph(sp['surface_ponderee'])+' m² x tarif DGFiP '+eur(chosen['tarif_1970'])+'/m² = <b>'+eur(chosen['vl_1970'])+'</b>.',st['AxNormalH']))
    story.append(Paragraph('Actualisation 1980 : x '+ph(fac['actualisation_1980'])+' ; coefficient national amalgamé jusqu’en '+ph(d['annee'])+' : x '+ph(fac['revalorisation_nationale'])+' ; facteur global : x '+ph(fac['coefficient_cumule'])+'.',st['AxNormalH']))
    story.append(Paragraph('VL revalorisée '+ph(d['annee'])+' = VL 1970 x facteur global = <b>'+eur(chosen.get('vl_annee',0))+'</b>.',st['AxNormalH']))
    story.append(Paragraph('Base foncière de la partie principale = 50 % de la VL revalorisée = <b>'+eur(chosen.get('base_tf',0))+'</b>.',st['AxNormalH']))
    story.append(Paragraph('3. Cotisations par taxe',st['AxHeadH']))
    if chosen.get('montants'):
        for k,montant in chosen['montants'].items():
            objet=rates.get(k) or {}
            taux=objet.get('taux')
            taux_str=f'{float(taux):.4f} %'.replace('.',',') if taux is not None else 'non documenté'
            story.append(Paragraph('<b>'+ph(LIBELLES.get(k,k))+'</b> (millésime '+ph(objet.get('annee_source','?'))+') : base '+eur(chosen['base_tf'])+' x '+ph(taux_str)+' = <b>'+eur(montant)+'</b>.',st['AxNormalH']))
        story.append(Spacer(1,6))
        story.append(Paragraph('<b>Sous-total de la partie principale : '+eur(chosen['total'])+'</b> (hors exonérations et frais).',st['AxNormalH']))
    else:
        story.append(Paragraph('Cotisations indisponibles : au moins un taux requis n’a pas été retrouvé ; aucune hypothèse de taux nul n’est retenue.',st['AxNormalH']))
    story.append(Spacer(1,6))
    story.append(Paragraph('<b>Contrôles :</b> classement et série à confirmer sur la fiche cadastrale ; dépendances éventuellement évaluées à part ; frais, exonérations et dégrèvements particuliers exclus. Montants arrondis pour la lecture.',st['AxTinyH']))
    story.append(Paragraph('Tarifs : '+ph(d.get('source_tarifs','DGFiP open data 2024')),st['AxTinyH']))
    story.append(Paragraph('Coefficients : '+ph(fac.get('source_departement',''))+' ; '+ph(fac.get('source_revalorisation','')),st['AxTinyH']))
    doc.build(story, onFirstPage=habiller_rapport, onLaterPages=habiller_rapport)
    data=out.getvalue()
    if not data.startswith(b'%PDF'):raise RuntimeError('Export PDF habitation invalide')
    return data
