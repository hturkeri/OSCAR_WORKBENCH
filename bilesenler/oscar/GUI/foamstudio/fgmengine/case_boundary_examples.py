"""Named example boundaries using the project's FGM and wall models."""

def boundary_examples(o,region,name,value,streams,solids):
    def bc(kind,val=value,extra=''):return f'type {kind}; {extra} value uniform {val};'
    def wall():
        if name=='U':return bc('noSlip')
        if name=='T':return bc('calculated')
        if name=='G':return bc('MarshakRadiation',extra='emissivityMode lookup; emissivity uniform 1;')
        if name=='Ydefault.carrier':return bc('calculated')
        if name in ('nut','alphat'):
            if o.turbulence=='fgmEWTKEpsilon':
                return bc('fgmEWTNutWallFunction' if name=='nut' else 'fgmEWTAlphatWallFunction',extra='Prt 0.85;' if name=='alphat' else '')
            if o.turbulence=='kEpsilon':
                return bc('nutkWallFunction' if name=='nut' else 'compressible::alphatWallFunction',extra='Prt 0.85;' if name=='alphat' else '')
            return bc('fixedValue',0)
        if o.turbulence=='kEpsilon' and name in ('k','epsilon'):
            return bc('kqRWallFunction' if name=='k' else 'epsilonWallFunction')
        return bc('zeroGradient')
    solid=region!=o.region
    patches={}
    if solid:
        patches['outerWall']=bc('zeroGradient')
        patches['fixedTemperatureWall']=bc('fixedValue')
        patches['to_'+o.region]=bc('compressible::fgmCoupledTemperature',extra=
            'Tnbr T; kappaMethod solidThermo; '+('qr none; qrNbr qr;' if o.radiation else ''))
    else:
        for patch,stream in [('inlet',streams[0]),('oxidizerInlet',streams[0]),('fuelInlet',streams[1])]:
            val=stream.get(name,value)
            if name=='U':patches[patch]=bc('fixedValue','(1 0 0)')
            elif name in ('p','p_rgh','G'):patches[patch]=bc('zeroGradient')
            elif name in ('T','nut','alphat','Ydefault.carrier'):patches[patch]=bc('calculated',val)
            else:patches[patch]=bc('fixedValue',val)
        if name in ('p','p_rgh'):patches['outlet']=bc('fixedValue')
        elif name in ('T','nut','alphat','Ydefault.carrier'):patches['outlet']=bc('calculated')
        elif name=='G':patches['outlet']=bc('zeroGradient')
        else:patches['outlet']=bc('inletOutlet',extra=f'inletValue uniform {value};')
        patches['walls']=wall()
        if o.solver.startswith('cht'):
            for s in sorted(solids):
                if name=='T':condition=bc('compressible::fgmCoupledTemperature',extra=
                    'Tnbr T; kappaMethod fluidThermo; '+('qr qr; qrNbr none;' if o.radiation else ''))
                elif name=='ha':condition=bc('fgmCoupledEnthalpy',extra=f'refValue uniform {value}; refGradient uniform 0; valueFraction uniform 0.5;')
                else:condition=wall()
                patches['to_'+s]=condition
    patches['symmetryPlane']='type symmetryPlane;'
    patches['frontAndBack']='type empty;'
    return '\n'.join(f'    {patch} {{ {condition} }}' for patch,condition in patches.items())
