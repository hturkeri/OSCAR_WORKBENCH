import sys, glob, time
F=__import__('os').path.dirname(__import__('os').path.dirname(__import__('os').path.dirname(__import__('os').path.abspath(__file__))))
sys.path.insert(0,F)
if __name__=='__main__':
    from fgm import Config, generate
    mech=glob.glob(F+'/mechanisms/Yao2017_SK54/*.yaml')[0]
    cfg=Config(mechanism=mech,fuel='NC12H26:1',oxidizer='O2:1,N2:3.76',fuel_temperature=300.,oxidizer_temperature=713.,
        pressure=16.4e5,z_count=50,flame_type='strained-premixed',counterflow_k=500.,max_cpu=4)
    t=time.time()
    generate(cfg,'/tmp/lf/manifold_sk54',overwrite=True)
    print('TOTAL_SECONDS',time.time()-t)
