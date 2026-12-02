"""Print the phase-split medians and the attribution rows from summary.json."""
import json
from pathlib import Path

summary = json.loads((Path(__file__).resolve().parent.parent / 'summary.json').read_text(encoding='utf-8'))
keys = ('total', 'scan', 'planner', 'adoption', 'review_observation', 'review_judgment', 'other')
for name, case in summary['cases'].items():
    print(f'== {name} ops={case["operations"]} counts={case["counts"]} fp={case["fingerprint"][0][:12]}')
    for side in ('base', 'candidate'):
        entry = case[side]
        cells = ' '.join(f'{k}={entry[k]["median"]:.2f}' for k in keys)
        print(f'  {side:9s} {cells}')
        print(f'  {"":9s} totals={[round(v, 2) for v in entry["total"]["samples"]]}')
        print(f'  {"":9s} obs={[round(v, 2) for v in entry["review_observation"]["samples"]]} '
              f'judge={[round(v, 2) for v in entry["review_judgment"]["samples"]]} '
              f'scan={[round(v, 2) for v in entry["scan"]["samples"]]} '
              f'planner={[round(v, 2) for v in entry["planner"]["samples"]]} '
              f'adopt={[round(v, 2) for v in entry["adoption"]["samples"]]}')
        calls = entry['calls_median_s']
        print(f'  {"":9s} adopt_obs_world={calls.get("adopt_plan_observed_world", 0):.3f} '
              f'adopt_verdict={calls.get("adopt_plan_verdict", 0):.3f} '
              f'adopt_candidate={calls.get("adopt_plan_candidate", 0):.3f} '
              f'subjects={entry["world_subjects"]} parents={entry["target_parents"]}')
        fs = {k: (entry['call_counts'][k], round(v, 3)) for k, v in calls.items() if k.startswith('fs.')}
        if fs:
            print(f'  {"":9s} fs={fs}')
        for key in ('length_check', 'execution_preflight'):
            if key in entry:
                print(f'  {"":9s} {key}={entry[key]}')
