"""Generate matched grey P1 radiation/conduction benchmarks (opaque solid)."""
import argparse
from pathlib import Path
import make_cht_benchmarks as b


def add_radiation(case):
    b.write(case/'constant/gas/radiationProperties', '''radiation on;
radiationModel P1;
solverFreq 1;
absorptionEmissionModel constantAbsorptionEmission;
constantAbsorptionEmissionCoeffs {
 absorptivity [0 -1 0 0 0 0 0] 100;
 emissivity [0 -1 0 0 0 0 0] 100;
 E [1 -1 -3 0 0 0 0] 0;
}
scatterModel none;
sootModel none;''')
    b.write(case/'constant/wall/radiationProperties', 'radiationModel none;')
    b.write(case/'constant/gas/boundaryRadiationProperties',
            '".*" { type lookup; emissivity 1; absorptivity 1; }')
    pats = {p: 'type symmetry;' for p in ('sides','front','back')}
    for p in ('outside','interface'):
        pats[p] = 'type MarshakRadiation; emissivityMode lookup; emissivity uniform 1; value uniform 3403.642;'
    b.field(case/'0/gas/G', '[1 0 -3 0 0 0 0]', 3403.642, pats)
    for region in ('gas','wall'):
        path=case/'0'/region/'T'
        text=path.read_text().replace('compressible::turbulentTemperatureCoupledBaffleMixed',
                                     'compressible::turbulentTemperatureRadCoupledMixed')
        text=text.replace('Tnbr T;', 'Tnbr T; qr '+('qr' if region=='gas' else 'none')+
                          '; qrNbr '+('none' if region=='gas' else 'qr')+';')
        path.write_text(text,newline='\n')
    path=case/'system/gas/fvSolution'
    path.write_text(path.read_text().replace('(U|Zmean', '(G|U|Zmean'),newline='\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=b.ROOT/'tutorials/chtRadiation')
    parser.add_argument('--cells', type=int, default=8)
    args = parser.parse_args()
    if args.cells < 2:
        parser.error('cells must be >= 2')
    b.BASE = args.output
    for transient in (False, True):
        for fgm in (False, True):
            case = b.make(('transient' if transient else 'steady') +
                          ('_fgm' if fgm else '_reference'), transient, fgm, args.cells)
            add_radiation(case)
            print(case)


if __name__ == '__main__':
    main()
