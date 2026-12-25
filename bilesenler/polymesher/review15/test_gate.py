"""Run in review_gate with python -B test_gate.py."""
from pathlib import Path
import itertools
import tempfile
import pm_gate as gate

def cube(case):
    p=case/"constant/polyMesh"
    p.mkdir(parents=True)
    points=list(itertools.product(range(4),repeat=3))
    faces={}
    for owner,(i,j,k) in enumerate(itertools.product(range(3),repeat=3)):
        a,b,c,d,e,f,g,h=[points.index((i+x,j+y,k+z)) for x,y,z in itertools.product(range(2),repeat=3)]
        for face in [(a,b,d,c),(e,g,h,f),(a,e,f,b),(c,d,h,g),(a,c,g,e),(b,f,h,d)]:
            key=tuple(sorted(face))
            if key in faces:faces[key][1]=owner
            else:faces[key]=[owner,-1,face]
    ordered=sorted(faces.values(),key=lambda t:(t[1]<0,t[0],t[1]))
    def write(key,typ,values):
        (p/key).write_text("FoamFile\n{\nversion 2.0;\nformat ascii;\nclass "+typ+";\nobject "+key+
            ";\n}\n"+str(len(values))+"\n(\n"+"\n".join(values)+"\n)\n",encoding="ascii")
    def vec(t):return "("+" ".join(map(str,t))+")"
    write("points","vectorField",list(map(vec,points)))
    write("faces","faceList",["4"+vec(t[2]) for t in ordered])
    write("owner","labelList",[str(t[0]) for t in ordered])
    write("neighbour","labelList",[str(t[1]) for t in ordered if t[1]>=0])
    write("boundary","polyBoundaryMesh",["walls\n{\ntype wall;\nnFaces 54;\nstartFace 54;\n}"])

if __name__=="__main__":
    from types import SimpleNamespace
    from workbench.engines.mesh_polymesher import PolyMesherEngine, EngineError
    with tempfile.TemporaryDirectory() as td:
        case=Path(td)/"cube"
        cube(case)
        ctx=SimpleNamespace(workdir=Path(td)/"job",log=print)
        engine=PolyMesherEngine()
        assert engine._passthrough(ctx,case,None).outputs["foam_case"]
        assert gate.check(case,foam=Path(td))["status"]=="ERROR"
        assert gate.evaluate(0,"Mesh OK.\n")==2
        assert gate.evaluate(0,"Failed 1 mesh checks.\nEnd\n")==1
        assert gate.evaluate(1,"Mesh OK.\nEnd\n")==2
        gate.LIMITS["minWeight"]=0.51
        assert gate.check(case)["status"]=="FAIL"
        gate.LIMITS["minWeight"]=0.05
        bad=gate.ROOT/"test/kutu_bl_yokCase"
        try:engine._passthrough(ctx,bad,None)
        except EngineError as exc:assert "concaveCells=101" in str(exc),exc
        else:raise AssertionError("bad mesh accepted")
        print("Checks passed")
