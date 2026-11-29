# Yao et al. (2017) n-dodecane SK54

Original article: A compact skeletal mechanism for n-dodecane with optimized semi-global low-temperature chemistry for diesel engine simulations. Fuel 191 (2017), 339-349.
DOI: https://doi.org/10.1016/j.fuel.2016.11.083
Publisher supplement: https://ars.els-cdn.com/content/image/1-s2.0-S001623611631184X-mmc1.zip
Retrieved: 2026-11-08.

Use Yao2017_SK54.yaml in OSCAR's chemical mechanism selector. Fuel species: NC12H26. Air: O2:1, N2:3.76. Contains 54 species and 269 reactions, with thermodynamic and transport data.

Original SK54.inp, SK54a.inp, SK54b.inp, therm.dat, tran.dat and the publisher ZIP are preserved. SK54 is the final version; SK54a/b are intermediate variants.

The only syntax normalization for Cantera conversion is ENDOFDATA -> END in the separate therm-cantera.dat file. No kinetic, thermodynamic or transport coefficients were changed. Cantera ck2yaml validation passed. Thermophysical properties and reaction rates were checked at 300 K/1 atm, 900 K/20 bar and 1500 K/60 bar. See validation.json for hashes and numerical results. These are loading/sanity checks, not independent experimental validation or a completed flamelet/PDF calculation.
