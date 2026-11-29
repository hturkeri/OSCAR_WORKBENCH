"""Built-in material database (Fluent-like defaults, SI units)."""
from __future__ import annotations

FLUIDS = {
    "air": dict(density=1.225, cp=1006.43, k=0.0242, mu=1.7894e-05, molweight=28.966,
                beta=0.00343, sutherland_as=1.458e-06, sutherland_ts=110.4),
    "water-liquid": dict(density=998.2, cp=4182.0, k=0.6, mu=0.001003, molweight=18.0153,
                         beta=0.000207, sutherland_as=0.0, sutherland_ts=0.0),
    "nitrogen": dict(density=1.138, cp=1040.67, k=0.0242, mu=1.663e-05, molweight=28.0134,
                     beta=0.00343, sutherland_as=1.407e-06, sutherland_ts=111.0),
    "helium": dict(density=0.1625, cp=5193.0, k=0.152, mu=1.99e-05, molweight=4.0026,
                   beta=0.00343, sutherland_as=1.484e-06, sutherland_ts=79.4),
    "engine-oil": dict(density=884.1, cp=1909.0, k=0.145, mu=0.486, molweight=280.0,
                       beta=0.0007, sutherland_as=0.0, sutherland_ts=0.0),
}

SOLIDS = {
    "aluminum": dict(density=2719.0, cp=871.0, k=202.4),
    "copper": dict(density=8978.0, cp=381.0, k=387.6),
    "steel": dict(density=8030.0, cp=502.48, k=16.27),
    "inconel-718": dict(density=8190.0, cp=435.0, k=11.4),
    "titanium-6al-4v": dict(density=4430.0, cp=526.3, k=6.7),
}
