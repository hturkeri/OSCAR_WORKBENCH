"""Map a table's single fuel species to the requested OpenFOAM liquid name."""
import math
import re

# Explicit identities only: never remove a generic N prefix (NH3, N2, etc.).
# Normal and iso hydrocarbons must remain distinct.
_LIQUID_ALIASES = {}
for _formula in ('C6H14', 'C7H16', 'C8H18', 'C9H20', 'C10H22',
                 'C12H26', 'C13H28', 'C14H30', 'C16H34'):
    for _alias in (_formula, 'N'+_formula, 'n'+_formula, 'n-'+_formula):
        _LIQUID_ALIASES[_alias] = _formula
_LIQUID_ALIASES.update({'IC8H18': 'IC8H18', 'iC8H18': 'IC8H18',
                        'METHANOL': 'CH3OH', 'methanol': 'CH3OH'})

def clean_liquid_name(name):
    name = name.strip()
    return _LIQUID_ALIASES.get(name, name)

def carrier_species_aliases(species_names, liquid_name=None):
    """Keep table names intact; alias only the requested liquid's carrier species."""
    aliases = [re.sub(r'[^A-Za-z0-9_]', '_', n) for n in species_names]
    if liquid_name:
        liquid = clean_liquid_name(liquid_name)
        matches = [i for i, name in enumerate(species_names)
                   if clean_liquid_name(name) == liquid]
        if len(matches) != 1:
            raise ValueError(f"Liquid {liquid!r} requires exactly one matching mechanism "
                             f"species; found {[species_names[i] for i in matches]}. "
                             "Check the fuel identity and species aliases.")
        aliases[matches[0]] = liquid
    if len(set(aliases)) != len(aliases):
        raise ValueError('Species name aliases collide; carrier names must be unique.')
    return aliases

def single_fuel_species(config):
    fuel=config['fuel']
    entries=fuel.items() if isinstance(fuel,dict) else (item.strip().rsplit(':',1) for item in fuel.split(',') if item.strip())
    active={}
    for name,amount in entries:
        amount=float(amount);name=name.strip()
        if not math.isfinite(amount) or amount<0:raise ValueError('Tablodaki yakıt bileşimi geçersiz.')
        if amount>0:active[name]=active.get(name,0)+amount
    return next(iter(active)) if len(active)==1 else None

def table_liquid_name(config):
    species=single_fuel_species(config)
    return clean_liquid_name(species) if species else ''
