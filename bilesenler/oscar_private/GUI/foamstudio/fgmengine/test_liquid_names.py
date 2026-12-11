import json,tempfile,unittest
from pathlib import Path
import cantera as ct
import numpy as np
from PySide6.QtWidgets import QApplication
from liquid_names import clean_liquid_name,table_liquid_name,carrier_species_aliases
from generator_gui import GeneratorWindow
from openfoam_case import CaseOptions,export_case
from test_openfoam_case import fixture

class LiquidNameTests(unittest.TestCase):
    def test_leading_letter_only(self):
        for old,new in [('NC12H26','C12H26'),('nC12H26','C12H26'),('CH3OH','CH3OH'),('NNC12H26','NNC12H26'),('N2','N2'),('NH3','NH3'),('nC3H8O','nC3H8O'),('IC8H18','IC8H18'),('NC8H18','C8H18'),('C2H5N','C2H5N')]:self.assertEqual(clean_liquid_name(old),new)
        self.assertEqual(table_liquid_name({'fuel':'NC12H26:1,N2:0'}),'C12H26')
        self.assertEqual(table_liquid_name({'fuel':'NC12H26:1,CH4:1'}),'')
    def test_carrier_identity_and_collisions(self):
        self.assertEqual(carrier_species_aliases(['NC12H26','N2','NH3'], 'NC12H26'),
                         ['C12H26','N2','NH3'])
        self.assertEqual(carrier_species_aliases(['NC8H18','IC8H18'], 'IC8H18'),
                         ['NC8H18','IC8H18'])
        for names, liquid in [(['NC12H26','C12H26'], 'C12H26'),
                              (['IC8H18'], 'C8H18'), (['a-b','a_b'], None)]:
            with self.assertRaises(ValueError): carrier_species_aliases(names,liquid)
    def test_bundled_policy_matches(self):
        root=Path(__file__).parent
        self.assertEqual((root/'liquid_names.py').read_bytes(),
                         (root/'FoamStudio/foamstudio/fgmengine/liquid_names.py').read_bytes())
    def test_gui_and_carrier_mapping(self):
        app=QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent/'output') as tmp:
            root=Path(tmp);source=root/'pdf';fixture(source)
            gas=ct.Solution('gri30.yaml');species=[]
            for sp in gas.species():
                if sp.name=='CH3OH':
                    data=sp.input_data;data['name']='METHANOL';sp=ct.Species.from_dict(data)
                species.append(sp)
            renamed=ct.Solution(thermo='ideal-gas',kinetics='gas',species=species,reactions=[],transport_model='mixture-averaged')
            mechanism=root/'renamed.yaml';renamed.write_yaml(str(mechanism))
            meta=json.loads((source/'metadata.json').read_text());cfg=meta['source_metadata']['config'];cfg.update(mechanism=str(mechanism),fuel='METHANOL:1');(source/'metadata.json').write_text(json.dumps(meta))
            with np.load(source/'table.npz') as data:payload={key:data[key].copy() for key in data.files}
            payload['columns']=np.array([str(n).replace('Y_CH3OH','Y_METHANOL') for n in payload['columns']]);np.savez(source/'table.npz',**payload)
            w=GeneratorWindow(root/'ui')
            try:
                w.export_source.setText(str(source));w.read_pdf_settings();self.assertEqual(w.case_form.controls['liquid'].text(),'CH3OH')
            finally:w.close();app.processEvents()
            target=root/'export';export_case(source,target,CaseOptions(solver='sprayFGMFoam',liquid='METHANOL'))
            self.assertIn('liquids { CH3OH;', (target/'constant/thermophysicalProperties').read_text())
            carrier=(target/'constant/fgmCarrierThermo').read_text()
            self.assertIn('"Y_METHANOL"',carrier);self.assertIn('\nCH3OH\n{',carrier);self.assertNotIn('\nMETHANOL\n{',carrier)
            report=json.loads((target/'constant/fgmCarrierThermo.json').read_text())
            self.assertEqual(next(s['alias'] for s in report['species'] if s['species']=='METHANOL'),'CH3OH')

if __name__=='__main__':unittest.main()
