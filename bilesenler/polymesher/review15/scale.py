"""Connected Cartesian control meshes for the I/O and validation path, independent of CAD."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import numpy as np
import bench,benchcheck

def generate(d,nx,ny,nz):
    from contextlib import ExitStack
    d=d/'constant/polyMesh'
    d.mkdir(parents=True)
    nc=nx*ny*nz
    npnt=(nx+1)*(ny+1)*(nz+1)
    nb=2*(nx*ny+nx*nz+ny*nz)
    ni=3*nc-nb//2
    nf=ni+nb
    row=nx+1
    plane=row*(ny+1)
    with ExitStack() as files:
        def start(key,kind,count):
            file=files.enter_context((d/key).open('wb'))
            file.write(('FoamFile\n{\n version 2.0;\n format binary;\n arch "LSB;label=32;scalar=64";\n class '+kind+';\n object '+key+';\n}\n'+str(count)+'\n(').encode())
            return file
        points=start('points','vectorField',npnt)
        for k in range(0,npnt,200000):
            i=np.arange(k,min(k+200000,npnt),dtype=np.int32)
            (np.column_stack((i%row,i//row%(ny+1),i//plane))*.001).tofile(points)
        own=start('owner','labelList',nf)
        nei=start('neighbour','labelList',ni)
        faces=start('faces','faceCompactList',nf+1)
        for k in range(0,nf+1,400000):
            (4*np.arange(k,min(k+400000,nf+1),dtype=np.int32)).tofile(faces)
        faces.write((')\n'+str(4*nf)+'\n(').encode())
        dims=np.array([nx,ny,nz],np.int32)
        stride=np.array([1,row,plane],np.int32)
        step=np.array([1,nx,nx*ny],np.int32)
        rings=np.array([[0,row,row+plane,plane],[0,plane,plane+1,1],[0,1,row+1,row]],np.int32)
        for side in (0,-1,1):
            for k in range(0,nc,120000):
                i=np.arange(k,min(k+120000,nc),dtype=np.int32)
                xyz=np.column_stack((i%nx,i//nx%ny,i//(nx*ny)))
                upper=(xyz==dims-1)
                r,axis=np.nonzero((~upper if side==0 else upper) if side>=0 else (xyz==0))
                i[r].tofile(own)
                if not side:(i[r]+step[axis]).tofile(nei)
                base=xyz[r]@stride
                if side>=0:base+=stride[axis]
                (base[:,None]+(rings[axis] if side>=0 else rings[axis,::-1])).tofile(faces)
        for f in (points,own,nei,faces):f.write(b')\n')
        bd=start('boundary','polyBoundaryMesh',1)
        bd.write(('\nwalls\n{\n type wall;\n nFaces %d;\n startFace %d;\n}\n)\n'%(nb,ni)).encode())
if __name__=='__main__':
    if sys.argv[1]=='create':generate(Path(sys.argv[2]),*map(int,sys.argv[3:]))
    else:
        for size in sys.argv[1:]:
            dims={'small':(10,10,10),'1M':(100,100,100),'5M':(200,200,125),'10M':(250,200,200)}[size]
            wd=bench.D/('control'+size)
            wd.mkdir()
            g=bench.run([sys.executable,'-B',__file__,'create',str(wd),*map(str,dims)],wd/'create.log',bench.D)
            assert not g['exit']
            r=benchcheck.check(wd,wd/'audit')
            assert r['status']=='PASS',r

