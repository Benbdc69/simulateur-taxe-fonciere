"""Tests sans Streamlit : fonctions métier extraites sans exécuter l'interface."""
import ast
import json
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from pypdf import PdfReader
from streamlit.testing.v1 import AppTest
from moteur import (COEFF_SURFACES, TAXES, TAXES_AVANT_2021, insee_cadastral_adresse, nom_commune_cadastrale,
                    secteur_automatique, localisation_automatique,
                    neutralisation_automatique, neutralisation_avec_teom_reference, tarif_automatique, estimation)
from historique_taux import resoudre, resoudre_tout, enregistrer
from exoneration_neuf import exon_neuf_non_habitation
from export_pdf import creer_pdf_estimation
from frais_gestion import estimer_frais
from planchonnement_saisie import preparer_planchonnement
from reforme_2017 import reconstituer_reforme

HERE=Path(__file__).resolve().parents[1]


def functions():
    tree=ast.parse((HERE/'parcours_express.py').read_text(encoding='utf-8'))
    selected=[node for node in tree.body if isinstance(node,ast.FunctionDef)
              and node.name in ('normaliser_identite','calculer_dossier')]
    ns=globals().copy()
    exec(compile(ast.Module(body=selected,type_ignores=[]),'parcours_express.py','exec'),ns)
    return ns

class TestParcoursExpress(unittest.TestCase):
    def setUp(self):
        self.fn=functions();self.ref=json.loads((HERE/'data/referentiel_initial.json').read_text(encoding='utf8'))
        self.bien=self.fn['normaliser_identite'](
            {'insee':'69387','departement':'69','section':'AC','numero':'0001','prefixe':'000'},
            {'insee':'69123','code_postal':'69007','commune':'Lyon'},self.ref)
        self.surfaces={'P1':100,'P2':20,'P3':0,'PK1':5,'PK2':0}

    def test_lyon_arrondissement_sans_commune_manuelle(self):
        self.assertEqual(self.bien['commune'],'LYON 7EME')
        self.assertEqual(self.bien['code_insee'],'69387')

    def test_ne_pas_inventer_total_sans_taux(self):
        result=self.fn['calculer_dossier'](self.ref,self.ref,self.bien,'BUR2',self.surfaces,2025)
        self.assertIsNone(result['result'])
        self.assertEqual(result['partial']['secteur'],4)
        self.assertGreater(result['partial']['valeur_locative_brute'],0)
        self.assertTrue(any('taux' in missing for missing in result['missing']))

    def test_un_total_avec_taux_documentes(self):
        import copy
        d=copy.deepcopy(self.ref)
        for k in TAXES:
            enregistrer(d,'69123',2025,k,0 if k not in ('commune','epci') else 0.55,
                        'Fixture de test')
        result=self.fn['calculer_dossier'](d,self.ref,self.bien,'BUR2',self.surfaces,2025)
        self.assertIsNotNone(result['result'])
        self.assertEqual(len(result['result']['lignes']),6)
        self.assertGreater(result['result']['total_estime'],0)

    def donnees_chateauneuf(self):
        bien = {'departement': '45', 'commune': 'Châteauneuf-sur-Loire', 'code_insee': '45082',
                'prefixe': '000', 'section': 'AB', 'numero': '0001'}
        ref = {'categories': self.ref['categories'], 'secteurs': {'45': [{'commune': bien['commune'], 'secteur': 2}]},
               'tarifs': {'45': {'2026': {'BUR2': {'2': 200}}}}, 'localisations': {'45': {'2026': []}},
               'neutralisations': {'45': [{'code_commune': '082', 'commune': .8, 'teom': .6}]}}
        for cle in TAXES:
            if cle != 'teom':
                enregistrer(ref, bien['code_insee'], 2026, cle, 20 if cle == 'commune' else 0, 'Fixture de test')
        return ref, bien

    def test_teom_indisponible_ou_confirmee_sur_avis(self):
        ref, bien = self.donnees_chateauneuf()
        calculer = self.fn['calculer_dossier']
        args = (ref, None, bien, 'BUR2', {'P1': 100}, 2026)
        incomplet = calculer(*args)
        self.assertIsNone(incomplet['result'])
        self.assertEqual(incomplet['missing'], ['taux : ' + TAXES['teom']])
        self.assertEqual(incomplet['resultat_hors_teom']['total_hors_frais'], 1600)
        self.assertNotIn('teom', [ligne['cle'] for ligne in incomplet['resultat_hors_teom']['lignes']])
        self.assertIsNone(calculer(*args, total_sans_ventilation=True)['resultat_hors_teom'])

        frais = estimer_frais({'commune': 1600}, 2026)
        pdf = creer_pdf_estimation({'annee': 2026, 'categorie': 'BUR2', 'bien': bien,
                                    'surfaces': {'P1': 100}, 'analyse': incomplet, 'frais_hors_teom': frais})
        lecteur = PdfReader(BytesIO(pdf))
        synthese = ' '.join(lecteur.pages[0].extract_text().split())
        self.assertIn('Estimation hors TEOM, frais inclus', synthese)
        self.assertIn('1 648 €', synthese)
        self.assertIn('La TEOM et les frais correspondants sont exclus', synthese)

        sans_teom = calculer(*args, taux_teom=0)
        self.assertFalse(sans_teom['missing'])
        self.assertIsNone(sans_teom['resultat_hors_teom'])
        self.assertEqual(sans_teom['result']['total_hors_frais'], 1600)
        self.assertTrue(sans_teom['taux']['teom']['zonage_confirme'])
        self.assertEqual(calculer(*args, taux_teom=10)['result']['total_hors_frais'], 2200)
        self.assertEqual(calculer(*args)['missing'], incomplet['missing'])

        ref['neutralisations']['45'][0].pop('teom')
        self.assertEqual(calculer(*args, taux_teom=0)['result']['total_hors_frais'], 1600)
        self.assertIsNone(calculer(*args, taux_teom=10)['result'])

    def test_saisie_teom_proposee_seulement_si_le_taux_manque(self):
        ref, bien = self.donnees_chateauneuf()
        chateauneuf = {'libelle': 'Place de la Mairie 45110 Châteauneuf-sur-Loire', 'insee': '45082',
                       'commune': bien['commune']}
        parcelle = {**bien, 'insee': '45082', 'recherche': 'Point dans la parcelle'}
        libelle = 'Taux de TEOM (%)'

        def simuler(app):
            app.run()
            self.assertFalse(any(champ.label == libelle for champ in app.text_input))
            next(champ for champ in app.selectbox if champ.label == 'Catégorie du local').select('BUR2').run()
            next(champ for champ in app.number_input if champ.label == 'P1 · Principale').set_value(100.0).run()
            next(b for b in app.button if b.label == 'Calculer mon estimation').click().run()
            self.assertFalse(app.exception, [x.value for x in app.exception])
            self.assertFalse(app.error, [x.value for x in app.error])

        with patch('saisie_adresse.saisir_adresse', return_value=(chateauneuf['libelle'], chateauneuf)), \
             patch('cadastre.parcelles_a_l_adresse', return_value=[parcelle]), \
             patch('mise_a_jour_simple.ouvrir_referentiel', return_value=ref), \
             patch('mise_a_jour_simple.synchroniser_dgfip', return_value={}), \
             patch('mise_a_jour_simple.synchroniser_taux', return_value={}):
            app = AppTest.from_file(str(HERE / 'parcours_express.py'))
            simuler(app)
            self.assertIn('Estimation hors TEOM, frais inclus', [m.label for m in app.metric])
            next(b for b in app.button if b.label == 'Modifier mes informations').click().run()
            next(champ for champ in app.text_input if champ.label == libelle).set_value('0').run()
            next(b for b in app.button if b.label == 'Calculer mon estimation').click().run()
            self.assertFalse(app.exception, [x.value for x in app.exception])
            self.assertEqual(app.session_state['_calcul_express']['analyse']['taux']['teom']['taux'], 0)
            self.assertIn('Taxe foncière estimée, frais inclus', [m.label for m in app.metric])
            self.assertTrue(any('TEOM · 0 €' in c.value for c in app.caption))

            enregistrer(ref, bien['code_insee'], 2026, 'teom', 10, 'Fixture de test')
            app = AppTest.from_file(str(HERE / 'parcours_express.py'))
            simuler(app)
            self.assertIn('Taxe foncière estimée, frais inclus', [m.label for m in app.metric])
            lignes = app.session_state['_calcul_express']['analyse']['result']['lignes']
            self.assertEqual(next(ligne['montant'] for ligne in lignes if ligne['cle'] == 'teom'), 600)
            self.assertTrue(any('TEOM incluse · 600 €' in c.value for c in app.caption))
            next(b for b in app.button if b.label == 'Modifier mes informations').click().run()
            self.assertFalse(any(champ.label == libelle for champ in app.text_input))

    def test_bourgoin_seuls_les_coefficients_des_parts_imposees_sont_requis(self):
        bien = {'departement': '38', 'commune': 'Bourgoin-Jallieu', 'code_insee': '38053',
                'prefixe': '000', 'section': 'AB', 'numero': '0001'}
        ref = {'secteurs': {'38': [{'commune': 'Bourgoin-Jallieu', 'secteur': 2}]},
               'tarifs': {'38': {'2026': {'BUR2': {'2': 200}}}}, 'localisations': {'38': {'2026': []}}}
        for cle in TAXES:
            enregistrer(ref, '38053', 2026, cle, {'commune': 20, 'teom': 8}.get(cle, 0), 'Données fictives')
        calculer = self.fn['calculer_dossier']
        args = (ref, None, bien, 'BUR2', {'P1': 100}, 2026)
        manque = calculer(*args, total_sans_ventilation=True)
        self.assertIn('département 38', manque['messages']['neutralisation'])
        self.assertEqual(manque['missing'], ['neutralisation : ' + TAXES['commune'],
                                             'neutralisation : ' + TAXES['teom'],
                                             'ventilation des surfaces bâties en P1/P2'])
        ref['neutralisations'] = {'38': [{'code_commune': '053', 'commune': .5, 'teom': .6}]}
        self.assertEqual(calculer(*args, total_sans_ventilation=True)['missing'],
                         ['ventilation des surfaces bâties en P1/P2'])
        calcul = calculer(*args)['result']
        self.assertAlmostEqual(calcul['total_hors_frais'], 1480)
        self.assertEqual([ligne['cle'] for ligne in calcul['lignes']], ['commune', 'teom'])

    def test_isere_referentiel_livre_et_priorite_au_prefixe_cadastral(self):
        self.assertEqual(len(self.ref['neutralisations_versions']['38']['2021+']), 536)
        coeffs, source, alertes = neutralisation_avec_teom_reference(
            {}, self.ref, '38', 'Bourgoin-Jallieu', 2026, '38053', '000')
        self.assertEqual(coeffs, {'commune': .359552, 'syndicat': .359552, 'epci': .358788,
                                 'taxes_speciales': .358788, 'teom': .311421, 'gemapi': .358788})
        self.assertIn('référentiel millésimé', source)
        self.assertEqual(alertes, [])
        self.assertIsNone(neutralisation_automatique(self.ref, '38', 'Bourgoin-Jallieu', 2020, '38053', '000')[0])
        coeffs, _ = neutralisation_automatique(self.ref, '38', 'Les Abrets en Dauphiné', 2026, '38001', '028')
        self.assertEqual(coeffs['commune'], .358273)
        coeffs, message = neutralisation_automatique(self.ref, '38', 'Les Abrets en Dauphiné', 2026, '38001')
        self.assertIsNone(coeffs)
        self.assertIn('contradictoires', message)

    def test_base_2016_planchonnement_sans_taux_historiques(self):
        ref = {
            'secteurs': {'69': [{'commune': 'LYON 7EME', 'secteur': 4}]},
            'tarifs': {'69': {'2017': {'BUR2': {'4': 200}}, '2025': {'BUR2': {'4': 300}},
                              '2026': {'BUR2': {'4': 300}}}},
            'localisations': {'69': {
                '2017': [{'commune': 'LYON 7EME', 'section': 'AC', 'parcelle': '0001', 'coefficient': 1.1}],
                '2024': [], '2026': [],
            }},
            'neutralisations_versions': {'69': {
                '2017-2020': [{'nom_commune': 'LYON 7EME', 'commune': .5, 'coef_departement': .7}],
                '2021+': [{'nom_commune': 'LYON 7EME', **dict.fromkeys(TAXES, .8)}],
            }},
        }
        for annee in (2025, 2026):
            for cle in TAXES:
                enregistrer(ref, '69123', annee, cle, 20 if cle == 'commune' else 0, 'Fixture')
        calculer = self.fn['calculer_dossier']
        args = (ref, ref, self.bien, 'BUR2', {'P1': 100})
        ancien = calculer(*args, 2025, historique='ancien', base_2016=10000)
        self.assertEqual(ancien['reforme_2017']['base_ancienne_2017'], 10040)
        self.assertAlmostEqual(ancien['reforme_2017']['vl_revisee_2017'], 22000)
        self.assertAlmostEqual(ancien['reforme_2017']['bases_neutralisees']['commune'], 8800)
        self.assertAlmostEqual(ancien['planchonnement']['corrections']['commune'], 620)
        self.assertEqual(ancien['result']['correction_lissage'], 0)
        self.assertAlmostEqual(ancien['result']['total_estime'], 2524)
        minoration = calculer(*args, 2026, historique='ancien', base_2016=5000)
        self.assertAlmostEqual(minoration['planchonnement']['corrections']['commune'], -1890)
        self.assertAlmostEqual(minoration['result']['total_estime'], 2022)
        frais = estimer_frais({l['cle']: l['montant'] for l in ancien['result']['lignes']}, 2025)
        pdf = creer_pdf_estimation({'annee': 2025, 'categorie': 'BUR2', 'bien': self.bien,
                                    'surfaces': {'P1': 100}, 'analyse': ancien, 'frais': frais})
        lecteur = PdfReader(BytesIO(pdf))
        self.assertIn('2 600 €', lecteur.pages[0].extract_text())
        texte = '\n'.join(page.extract_text() for page in lecteur.pages)
        self.assertIn('Calcul du planchonnement', texte)
        self.assertNotIn('lissage', texte.lower())
        self.assertAlmostEqual(calculer(*args, 2026, historique='ancien', base_2016=10000)['result']['total_estime'], 2524)
        for cle in TAXES_AVANT_2021:
            enregistrer(ref, '69123', 2017, cle, {'commune': 20, 'departement': 10}.get(cle, 0), 'Fixture')
        imposition_2017 = calculer(*args, 2017, historique='ancien', base_2016=10000)
        self.assertTrue(any(ligne['cle'] == 'departement' for ligne in imposition_2017['result']['lignes']))
        self.assertIsNone(calculer(*args, 2025, historique='recent', base_2016=10000)['reforme_2017'])

        ref['localisations']['69'].pop('2017')
        enregistrer(ref, '69123', 2025, 'teom', 10, 'Fixture', remplacer=True)
        incomplet = calculer(*args, 2025, historique='ancien', base_2016=10000, avec_replis=False)
        self.assertFalse(incomplet['planchonnement']['applique'])
        indicatif = calculer(*args, 2025, historique='ancien', base_2016=10000)
        self.assertAlmostEqual(indicatif['planchonnement']['corrections']['commune'], 1020)
        self.assertAlmostEqual(indicatif['planchonnement']['corrections']['teom'], 1020)
        self.assertIn('coefficient de droit commun de 1', indicatif['planchonnement']['reserve'])
        self.assertIn('ordures ménagères', indicatif['planchonnement']['reserve'])
        self.assertAlmostEqual(indicatif['result']['total_estime'], 3906)

if __name__=='__main__': unittest.main()
