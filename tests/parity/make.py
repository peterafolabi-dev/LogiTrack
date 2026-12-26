"""Writes answers.json: what the server's road brain says for random trips, floods and moments. check.mjs asks the browser's."""
import json, os, random, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import importlib.util
spec = importlib.util.spec_from_file_location("roads", ROOT / "shipments/services/roads.py"); R = importlib.util.module_from_spec(spec); spec.loader.exec_module(R)
R.net.cache_clear()
rnd, n, out = random.Random(7), R.net(), []
for _ in range(60):
    a, b = rnd.sample(list(n.city.values()), 2); t0 = 1798300000 + rnd.randrange(0, 86400)
    j = R.start_journey(a, b, t0); steps = []
    blocks, t = {}, t0
    for _ in range(3):
        t = t + rnd.random() * max(60, (j["eta"] or t + 90000) - t) * .6
        road = rnd.choice(j["spans"])[0] if j["spans"] else 0
        blocks.setdefault(road, []).append((round(rnd.uniform(.1, .9), 3), rnd.choice([None, None, t + rnd.randrange(3600, 40000)])))
        j, what = R.reroute(j, t, blocks); p = R.at(j, t + 20000)
        steps.append({"t": t, "blocks": [[k, list(v)] for k, v in blocks.items()], "eta": j["eta"], "text": what and what["text"], "minutes": what and what["minutes"], "at": p})
    out.append({"a": a, "b": b, "t0": t0, "first": j["first_eta"], "steps": steps})
(Path(__file__).parent / "answers.json").write_text(json.dumps(out))
