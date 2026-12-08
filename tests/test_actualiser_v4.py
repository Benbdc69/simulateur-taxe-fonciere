import hashlib, json, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from requests import HTTPError, Response
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import actualiser
import imports_dgfip

class ActualiserV4Tests(unittest.TestCase):
    def test_multi_departement_staged_no_silent_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            base=root/'base.json'; active=root/'local.json'; pending=root/'en_attente'/'proposition.json'
            ref={'tarifs':{'42':{'2025':{'BUR2':{'4':111}}}},
                 'localisations':{'42':{}},'secteurs':{'42':[]},
                 'neutralisations':{'42':[]},'sources':{}}
            base.write_text(json.dumps(ref),encoding='utf8')
            def fetch(url):return url.encode('utf8')
            def parse(blob,url,kind):
                if kind=='tarifs':rows={'BUR2':{'1':200}}
                elif kind=='secteurs':rows=[{'nom_commune':'PARIS','secteur':1}]
                elif kind=='localisations':rows=[{'nom_commune':'PARIS','coefficient':1.1}]
                else:rows=[{'nom_commune':'PARIS','commune':0.5,'teom':0.88}]
                return rows,hashlib.sha256(blob).hexdigest()
            with patch.object(actualiser,'BASE',base),patch.object(actualiser,'ACTIVE',active),\
                patch.object(actualiser,'PENDING',pending),patch.object(actualiser,'LOG',root/'log.txt'):
                result=actualiser.preparer_proposition(2026,['75','42'],fetch=fetch,parse=parse)
                self.assertEqual(result['changements'],10)
                self.assertFalse(active.exists())
                self.assertTrue(pending.exists())
                proposal=json.loads(pending.read_text(encoding='utf8'))
                self.assertEqual(proposal['referentiel']['tarifs']['42']['2025'],ref['tarifs']['42']['2025'])
                self.assertIn('75',proposal['referentiel']['tarifs'])
                self.assertIn('2021+',proposal['referentiel']['neutralisations_versions']['75'])
                self.assertIn('2017-2020',proposal['referentiel']['neutralisations_versions']['75'])
                with self.assertRaisesRegex(ValueError,'déjà en attente'):
                    actualiser.preparer_proposition(2026,['75'],fetch=fetch,parse=parse)

    def test_classeur_de_neutralisation_deplace_retrouve_sur_la_page_officielle(self):
        direct = imports_dgfip.url_fichier('38', 'neutralisations', 2021)
        nouveau = 'https://www.impots.gouv.fr/sites/default/files/coef-neut-ap21-38_1.xlsx'
        page = Response()
        page.status_code = 200
        page._content = (
            f'<a href="{direct}">Ancien lien</a>'
            f'<a href="{nouveau}">Isère à compter de 2021</a>'
            '<a href="/coef-neut-38.ods">Isère jusqu’en 2020</a>'
            '<a href="/coef-neut-ap21-39.ods">Autre département</a>'
            '<a href="https://example.com/coef-neut-ap21-38.ods">Autre site</a>'
        ).encode()
        absent = Response()
        absent.status_code = 404

        def telecharger(url):
            if url == direct:
                raise HTTPError('Fichier déplacé', response=absent)
            self.assertEqual(url, nouveau)
            return b'classeur de test'

        with tempfile.TemporaryDirectory() as dossier:
            racine = Path(dossier)
            base, proposition = racine / 'base.json', racine / 'proposition.json'
            base.write_text('{}', encoding='utf8')
            lignes = [{'nom_commune': 'BOURGOIN-JALLIEU', 'code_commune': '053', 'commune': .4}]
            with patch.object(actualiser, 'BASE', base), patch.object(actualiser, 'ACTIVE', racine / 'actif.json'), \
                 patch.object(actualiser, 'PENDING', proposition), patch.object(actualiser, 'journal'), \
                 patch.object(actualiser, 'publication_attendue', return_value=[('neutralisations', 2021)]), \
                 patch.object(imports_dgfip.requests, 'get', return_value=page) as consulter:
                bilan = actualiser.preparer_proposition(2026, ['38'], fetch=telecharger,
                                                         parse=lambda blob, url, nature: (lignes, 'test'))
            self.assertEqual(bilan['echecs'], [])
            consulter.assert_called_once_with(imports_dgfip.PAGE, timeout=(6, 12))
            ref = json.loads(proposition.read_bytes())['referentiel']
            self.assertEqual(ref['neutralisations_versions']['38']['2021+'], lignes)
            self.assertEqual(ref['sources']['38/neutralisations/2021']['url'], nouveau)

if __name__=='__main__':unittest.main()
