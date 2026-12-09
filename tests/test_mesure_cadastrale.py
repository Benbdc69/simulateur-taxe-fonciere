import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image
from pypdf import PdfReader
import requests
from streamlit.testing.v1 import AppTest

from export_pdf import creer_pdf_estimation
from mesure_cadastrale import GEODE, mesurer_dessins, surface_dessinee
from plan_mesures_pdf import HAUTEUR_CARTE, VERS_CARTE, charger_photo_aerienne
from presentation_pdf import LARGEUR


def rectangle(x=4.84, y=45.75):
    est, _, _ = GEODE.fwd(x, y, 90, 10)
    _, nord, _ = GEODE.fwd(x, y, 0, 10)
    return {'type': 'Feature', 'geometry': {'type': 'Polygon',
            'coordinates': [[(x, y), (est, y), (est, nord), (x, nord), (x, y)]]}}


def image_jpeg(taille):
    image = BytesIO()
    Image.new('RGB', taille, '#888866').save(image, format='JPEG')
    return image.getvalue()


class MesureCadastraleTests(unittest.TestCase):
    def test_surface_metrique_et_chevauchement(self):
        contour = rectangle()
        self.assertAlmostEqual(surface_dessinee([contour]), 100, delta=0.05)
        self.assertEqual(surface_dessinee([contour, contour]), surface_dessinee([contour]))
        self.assertAlmostEqual(surface_dessinee([contour, rectangle(x=4.85)]), 200, delta=0.10)
        self.assertEqual(surface_dessinee([]), 0)
        surface, trace = mesurer_dessins([contour, contour, rectangle(x=4.85)])
        self.assertAlmostEqual(surface, 200, delta=0.1)
        self.assertEqual(trace['type'], 'MultiPolygon')
        self.assertEqual(len(trace['coordinates']), 2)

    def test_photo_ign_cadree_sur_les_mesures_et_repli_si_indisponible(self):
        plan = {'emprise': rectangle()['geometry'], 'pk2': rectangle(x=4.8402)['geometry']}
        taille = (round(LARGEUR * 2.5), round(HAUTEUR_CARTE * 2.5))
        photo = image_jpeg(taille)
        with patch('plan_mesures_pdf.requests.get', return_value=Mock(content=photo)) as appel:
            self.assertEqual(charger_photo_aerienne(plan, LARGEUR), photo)
        params = appel.call_args.kwargs['params']
        self.assertEqual(params['LAYERS'], 'ORTHOIMAGERY.ORTHOPHOTOS')
        self.assertEqual(params['CRS'], 'EPSG:3857')
        self.assertEqual((params['WIDTH'], params['HEIGHT']), taille)
        gauche, bas, droite, haut = map(float, params['BBOX'].split(','))
        for trace in plan.values():
            for lon, lat in trace['coordinates'][0]:
                x, y = VERS_CARTE.transform(lon, lat)
                self.assertTrue(gauche < x < droite and bas < y < haut)
        with patch('plan_mesures_pdf.requests.get', side_effect=requests.Timeout):
            self.assertIsNone(charger_photo_aerienne(plan, LARGEUR))
        with patch('plan_mesures_pdf.requests.get', return_value=Mock(content=b'<ServiceException/>')):
            self.assertIsNone(charger_photo_aerienne(plan, LARGEUR))

    def test_report_automatique_du_total_ventile_et_du_parking(self):
        emprise = rectangle()['geometry']
        parking = rectangle(x=4.8402)['geometry']
        parcelle = {'geometry': emprise, 'insee': '69387', 'section': 'AB', 'numero': '0123', 'prefixe': '000',
                    'commune': 'Lyon', 'recherche': 'Point dans la parcelle'}
        photo = image_jpeg((round(LARGEUR * 2.5), round(HAUTEUR_CARTE * 2.5)))
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / 'parcours_express.py'))
        with patch('saisie_adresse.saisir_adresse', return_value=('12 rue Test', {'libelle': '12 rue Test'})), \
             patch('mesure_cadastrale.parcelles_a_l_adresse', return_value=[parcelle]), \
             patch('cadastre.parcelles_a_l_adresse', return_value=[parcelle]), \
             patch('mise_a_jour_simple.synchroniser_dgfip', return_value={}), \
             patch('mise_a_jour_simple.synchroniser_taux', return_value={}), \
             patch('plan_mesures_pdf.requests.get', return_value=Mock(content=photo)), \
             patch('mesure_cadastrale.carte_mesure', side_effect=lambda _, cle: (100, emprise) if cle.endswith('_local') else (45, parking)), \
             patch('mesure_cadastrale.st_folium') as carte_resultat:
            app.run()
            next(b for b in app.button if b.label == 'Charger la carte du bien').click().run()
            self.assertFalse(app.exception, [x.value for x in app.exception])
            next(n for n in app.number_input if n.label.startswith('Nombre de niveaux occupés')).set_value(3).run()
            self.assertIn('300 m²', [m.value for m in app.metric])
            next(n for n in app.number_input if n.label.startswith('Part du total')).set_value(240.0).run()
            next(b for b in app.button if b.label == 'Reporter P1 et P2 dans l’estimation').click().run()
            next(b for b in app.button if b.label == 'Reporter dans PK2').click().run()
            self.assertFalse(app.exception, [x.value for x in app.exception])
            attendus = {'P1 · Principale': 240, 'P2 · Secondaire couverte': 60,
                        'PK2 · Stationnement non couvert': 45}
            for libelle, valeur in attendus.items():
                self.assertEqual(next(n.value for n in app.number_input if n.label == libelle), valeur)

            next(s for s in app.selectbox if s.label == 'Catégorie du local').select('BUR2').run()
            next(b for b in app.button if b.label == 'Calculer mon estimation').click().run()
            self.assertFalse(app.exception, [x.value for x in app.exception])
            dossier = app.session_state['_calcul_express']
            self.assertEqual(dossier['mesures']['plan']['emprise'], emprise)
            self.assertEqual(dossier['mesures']['plan']['pk2'], parking)
            self.assertTrue(any('300,00 m² de surface bâtie mesurée' in v.value for v in app.markdown))
            carte = carte_resultat.call_args.args[0]
            self.assertIn('Stationnement non couvert', carte.get_root().render())
            page = PdfReader(BytesIO(creer_pdf_estimation(dossier))).pages[-1]
            texte = ' '.join(page.extract_text().split())
            for attendu in ('Tracés des surfaces mesurées', '300,00 m² de surface bâtie mesurée',
                            '45,00 m² mesurés', 'P1 · 240,00 m²', 'INSEE 69387', 'Photographie aérienne © IGN'):
                self.assertIn(attendu, texte)
            self.assertIn((round(LARGEUR * 2.5), round(HAUTEUR_CARTE * 2.5)),
                          [image.image.size for image in page.images])
            sans_photo = PdfReader(BytesIO(creer_pdf_estimation({**dossier, 'photo_aerienne': None}))).pages[-1]
            self.assertIn('Fond photographique IGN indisponible', sans_photo.extract_text())
