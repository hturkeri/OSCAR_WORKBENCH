"""Extract numeric tables, not digitized curves, from pdftotext -layout output."""
from pathlib import Path
import csv,hashlib,json,re,sys

ROOT=Path(__file__).resolve().parent
HEADERS={
 'A3':'r_mm ur ur_u uz uz_u ut ut_u umag umag_u',
 'A4':'r_mm ur ur_u uz uz_u ut ut_u umag umag_u',
 'A5':'r_mm z_mm ur ur_u uz uz_u ut ut_u ur_rms ur_rms_u uz_rms uz_rms_u ut_rms ut_rms_u',
 'A6':'r_mm z_mm ur ur_u uz uz_u ut ut_u ur_rms ur_rms_u uz_rms uz_rms_u ut_rms ut_rms_u',
 'A7':'z_mm r_mm r_u_mm D32_um D32_u_um number_cm3 number_u_cm3 flux_cm_s flux_u_cm_s angle_deg',
 'A8':'r_mm z_mm uz uz_u ur ur_u',
 'A9':'r_mm angle_deg X_CO X_CO_u X_CO2 X_CO2_u X_CH3OH X_CH3OH_u'}

def extract(source):
    rows={k:[] for k in HEADERS};table=None
    for page,text in enumerate(Path(source).read_text(encoding='utf-8').split('\f'),1):
        if page<16:continue
        for line in text.splitlines():
            match=re.fullmatch(r'\s*TABLE (A[3-9])\s*',line)
            if match:table=match[1];continue
            if table is None:continue
            line=line.replace('⫺','-').replace('−','-').replace('—','0')
            tokens=line.split()
            if len(tokens)!=len(HEADERS[table].split()):continue
            try:values=list(map(float,tokens))
            except ValueError:continue
            rows[table].append([*values,page])
    out=ROOT/'reference';out.mkdir(exist_ok=True)
    for name,values in rows.items():
        if not values:raise ValueError('Empty '+name)
        if name in ('A3','A4'):
            n=len(values)//2
            assert len(values)%2==0
            assert [r[0] for r in values[:n]]==[r[0] for r in values[n:]]
            # The lower block is RMS, NOT an additional set of mean velocities.
            for suffix,part in [('mean',values[:n]),('rms',values[n:])]:
                with (out/(name+'_'+suffix+'.csv')).open('w',newline='') as f:
                    w=csv.writer(f);w.writerow(HEADERS[name].split()+['pdf_page']);w.writerows(part)
        else:
            with (out/(name+'.csv')).open('w',newline='') as f:
                w=csv.writer(f);w.writerow(HEADERS[name].split()+['pdf_page']);w.writerows(values)
    manifest={'url':'https://tsapps.nist.gov/publication/get_pdf.cfm?pub_id=916787',
              'doi':'10.1016/S0010-2180(01)00374-1','extraction':'pdftotext -layout; Unicode minus normalized; A3/A4 split mean/RMS',
              'pdf_sha256':hashlib.sha256((out/'Widmann-Presser-2002.pdf').read_bytes()).hexdigest(),
              'counts':{k:len(v) for k,v in rows.items()},'data_are_experimental':True}
    (out/'provenance.json').write_text(json.dumps(manifest,indent=2))
    print(manifest['counts'])

if __name__=='__main__':extract(sys.argv[1])
