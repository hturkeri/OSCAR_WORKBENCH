"""Keep transient massTotal/parcel count consistent with the requested run length."""
from pathlib import Path
import argparse
import json
import math
import re


def configure(case, end_time=None, delta_t=None):
    case = Path(case)
    control_path = case/'system/controlDict'
    control = control_path.read_text(encoding='utf-8')
    def value(name):
        return float(re.search(r'(?m)^\s*'+name+r'\s+([^;]+);', control)[1])
    end_time = value('endTime') if end_time is None else end_time
    delta_t = value('deltaT') if delta_t is None else delta_t
    if not math.isfinite(end_time) or not math.isfinite(delta_t) or end_time <= 0 or delta_t <= 0:
        raise ValueError('endTime and deltaT must be positive finite seconds')
    rates = json.loads((case/'injection_rates.json').read_text())
    path = case/'constant/sprayCloudProperties'
    cloud = path.read_text(encoding='utf-8')
    for name, rate in rates.items():
        # Generated Sydney coneInjection entries occupy one line each.
        pattern = r'(?m)^(\s*'+re.escape(name)+r'\s*\{[^\n]+)$'
        def update(match):
            line = match[1]
            for key, number in [('massTotal', rate*end_time), ('duration', end_time),
                                ('parcelsPerInjector', end_time/delta_t)]:
                line, count = re.subn(r'\b'+key+r'\s+[^;]+;', f'{key} {number:.16g};', line)
                if count != 1:
                    raise ValueError(f'{name}: expected one {key}')
            return line
        cloud, count = re.subn(pattern, update, cloud)
        if count != 1:
            raise ValueError(f'Missing or duplicate injector {name}')
    for key, number in [('endTime', end_time), ('deltaT', delta_t)]:
        control = re.sub(r'(?m)^(\s*)'+key+r'\s+[^;]+;', rf'\g<1>{key} {number:.16g};', control)
    path.write_text(cloud, encoding='utf-8')
    control_path.write_text(control, encoding='utf-8')
    report = dict(end_time_s=end_time, delta_t_s=delta_t, injectors=len(rates),
                  total_wedge_mass_flow_kg_s=sum(rates.values()),
                  total_wedge_mass_kg=sum(rates.values())*end_time,
                  parcels_per_injector=end_time/delta_t)
    (case/'hybrid_settings.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--case', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--end-time', type=float)
    parser.add_argument('--delta-t', type=float)
    args = parser.parse_args()
    configure(args.case, args.end_time, args.delta_t)
