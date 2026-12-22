import json
import unittest
from unittest.mock import patch
import numpy as np
import tempfile
from pathlib import Path
import cantera as ct
import fgm
from fgm import (Config, generate, counterflow_mass_fluxes, stream_enthalpies, set_inlet,
                 solve_reference_flame)


class CounterflowTests(unittest.TestCase):
    def test_user_flux_prescription(self):
        # u_u=K L/2, u_b=K L sqrt(rho_u/rho_b)/4.
        # The user's factor 0.5 implies reactant momentum flux is 4x product.
        ru, rb = 1.2, .15
        mu, mb = counterflow_mass_fluxes(500., .04, ru, rb)
        self.assertAlmostEqual(mu / ru, 10.)
        self.assertAlmostEqual(mb / rb, 5.*np.sqrt(8.))
        self.assertAlmostEqual((mu**2/ru)/(mb**2/rb), 4.)

    def test_mode_and_k_validation(self):
        Config(flame_type='counterflow-premixed').validate()
        self.assertEqual(Config().counterflow_k, 500.)
        self.assertEqual(Config().flame_type, 'counterflow-premixed')
        for fields in ({'flame_type':'diffusion'}, {'counterflow_k':0},
                       {'counterflow_k':float('nan')}):
            with self.assertRaises(ValueError):
                Config(**fields).validate()

    def test_pure_fuel_solve_boundary_and_degenerate_table(self):
        cfg=Config(flame_type='counterflow-premixed',c_count=3,defect_number=3,
                   slope=.15,curve=.25)
        gas=ct.Solution(cfg.mechanism)
        gas.transport_model='unity-Lewis-number'
        hf,ho=stream_enthalpies(gas,cfg)
        h=set_inlet(gas,cfg,1.,0.,hf,ho)
        yu=gas.Y.copy()
        weights={gas.species_index(s):1. for s in ('CO2','H2O','CO')}
        with tempfile.TemporaryDirectory() as directory:
            table,summary=solve_reference_flame(cfg,gas,weights,1.,h,np.linspace(0,1,3),
                np.array([-1.,0.,1.]),Path(directory),0,lambda _:None)
            self.assertIsNone(summary['phi'])
            self.assertTrue(summary['progress_degenerate'])
            self.assertLess(summary['product_boundary_species_error'],1e-12)
            self.assertLess(abs(summary['product_boundary_temperature_error_K']),1e-8)
            np.testing.assert_allclose(table[:,1,11:-3],np.tile(yu,(3,1)),atol=1e-12)
            np.testing.assert_allclose(table[...,5:7],0.,atol=1e-15)
            np.testing.assert_allclose(table[:,1,7],h,atol=1e-4)
            self.assertNotIn('flame_speed_m_s',summary)


class EveryFlameSolvedTests(unittest.TestCase):
    """Failed counterflow flames get other numerics, never a neighbour's solution."""
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.out=Path(directory.name)
        self.cfg=Config(mechanism='h2o2.yaml',fuel='H2:1',progress='H2O:1',flame_type='counterflow-premixed',
                        z_count=5,c_count=5,defect_number=3,max_cpu=1,width=.01,slope=.25,curve=.4,
                        minimum_temperature=290.)

    def solve(self,attempt):
        gas=ct.Solution(self.cfg.mechanism)
        gas.transport_model='unity-Lewis-number'
        hf,ho=stream_enthalpies(gas,self.cfg)
        h=set_inlet(gas,self.cfg,.02,0.,hf,ho)
        with patch('fgm._attempt_flame',attempt):
            return solve_reference_flame(self.cfg,gas,{gas.species_index('H2O'):1.},.02,h,
                np.linspace(0,1,5),np.array([-1.,0.,1.]),self.out,1,lambda _:None)

    def test_nonconvergence_tries_the_next_numerics_at_the_same_conditions(self):
        calls=[]
        def attempt(config,gas,weights,z,h,c,eta,state,width,numerics,limit):
            calls.append((numerics.name,width,gas.T,gas['H2'].Y[0]))
            if len(calls)<4:
                raise ct.CanteraError('no convergence') if len(calls)%2 else TimeoutError('slow')
            return real(config,gas,weights,z,h,c,eta,state,width,numerics,limit)
        real=fgm._attempt_flame
        _,summary=self.solve(attempt)
        self.assertEqual([c[0] for c in calls],[n.name for n in fgm.COUNTERFLOW_NUMERICS[:4]])
        self.assertEqual(len({c[1:] for c in calls}),1)
        self.assertEqual((summary['numerics'],summary['solve_attempts']),(calls[-1][0],4))

    def test_weak_mixture_skips_all_free_flame_starts(self):
        calls=[]
        def attempt(*args):
            calls.append(args[-2])
            if args[-2].velocity_ratio:
                raise fgm.FlameStartUnavailable('no free flame')
            return real(*args)
        real=fgm._attempt_flame
        self.solve(attempt)
        self.assertEqual([bool(n.velocity_ratio) for n in calls],[True,False])

    def test_free_flame_start_and_plain_start_give_the_same_flame(self):
        tables=[]
        for name in ('free-flame-start','uniform-65'):
            only=tuple(n for n in fgm.COUNTERFLOW_NUMERICS if n.name==name)
            self.cfg.width,self.cfg.slope,self.cfg.curve=.02,.06,.12
            with patch('fgm.COUNTERFLOW_NUMERICS',only):
                values,summary=self.solve(fgm._attempt_flame)
            self.assertEqual(summary['numerics'],name)
            tables.append(values)
        np.testing.assert_allclose(tables[0][...,0],tables[1][...,0],rtol=5e-3)
        peak=tables[1][...,6].max()
        np.testing.assert_allclose(tables[0][...,6],tables[1][...,6],atol=.03*peak)

    def test_attached_flame_gets_a_wider_domain(self):
        # K*width/2 = 0.05 m/s is far below the burning velocity of this mixture.
        self.cfg.width=2e-4
        _,summary=self.solve(fgm._attempt_flame)
        self.assertGreater(summary['domain_width_m'],2e-4)
        self.assertGreater(summary['solve_attempts'],1)
        self.assertLess(summary['progress_unburned'],
                        2*fgm.INLET_ATTACHMENT_TOLERANCE*summary['progress_burned'])

    def test_flame_sheet_position_balances_the_layers(self):
        # rho_u*u^2 is 4x rho_b*u_b^2; with a cold flame (rho_b=rho_u) and no burning
        # velocity the stagnation plane is at 2/3 of the domain.
        position,stagnation,_,_,profiles=fgm.locate_flame(10.,5.,1.,1.,1e-9,.03)
        self.assertAlmostEqual(stagnation,.02,places=6)
        position,stagnation,spread,pressure,profiles=fgm.locate_flame(4.,5.,6.,1.,1.,.01)
        x=np.array([0.,position*(1-1e-9),position*(1+1e-9),stagnation,.01])
        u,v=profiles(x)
        np.testing.assert_allclose(u,[4.,1.,6.,0.,-5.],atol=1e-5)
        np.testing.assert_allclose(v[[0,-1]],0.,atol=1e-9)
        self.assertAlmostEqual(v[1],v[2],places=3)
        with self.assertRaises(fgm.FlameStartUnavailable):
            fgm.locate_flame(1.,5.,6.,1.,2.,.01)

    def test_stalled_solve_is_stopped_but_a_converging_one_is_not(self):
        class Flame:
            def set_interrupt(self,f): self.interrupt=f
            def set_steady_callback(self,f): self.converged=f
        flame=Flame()
        clock=[0.]
        with patch('fgm.time.monotonic',lambda:clock[0]):
            fgm._limit_time(flame,10.)
            for _ in range(4):
                clock[0]+=9.
                flame.interrupt(0.); flame.converged(0.)
            clock[0]+=11.
            with self.assertRaises(TimeoutError):
                flame.interrupt(0.)

    def test_numerics_are_exhausted_before_giving_up(self):
        calls=[]
        def attempt(*args):
            calls.append((args[-2].name,args[-1]))
            raise ct.CanteraError('no convergence')
        with self.assertRaisesRegex(fgm.FlameAttemptRejected,'No converged flame'):
            self.solve(attempt)
        self.assertEqual(len(calls),fgm.COUNTERFLOW_CYCLES*len(fgm.COUNTERFLOW_NUMERICS))
        self.assertEqual(calls[-1][1],calls[len(fgm.COUNTERFLOW_NUMERICS)-1][1]*2**(fgm.COUNTERFLOW_CYCLES-1))

    def test_only_interior_flames_are_solved_and_none_is_interpolated(self):
        out=self.out/'manifold'
        generate(self.cfg,out,log=lambda _:None)
        attempts=json.loads((out/'metadata.json').read_text(encoding='utf-8'))['flame_attempts']
        self.assertEqual([a['status'] for a in attempts],['pure_stream','solved','solved','solved','pure_stream'])
        previous={p.name:p.read_bytes() for p in out.iterdir()}
        real=fgm._flame_job
        def one_fails(job):
            result=real(job)
            return (2,None,None,'no solution',1.,[]) if job[1]==2 else result
        with patch('fgm.completed_map',lambda fn,jobs,workers:map(one_fails,jobs)), \
                patch('fgm.interpolate_enthalpy_slice') as interpolate:
            with self.assertRaisesRegex(RuntimeError,'1 of 3 counterflow flames'):
                generate(self.cfg,out,log=lambda _:None,overwrite=True)
        interpolate.assert_not_called()
        self.assertEqual({p.name:p.read_bytes() for p in out.iterdir()},previous)


if __name__ == '__main__':
    unittest.main()
