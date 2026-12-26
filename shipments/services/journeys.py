"""Joins the road brain (roads.py, which knows nothing about Django) to shipments and road reports."""
from datetime import datetime

from django.db import transaction
from django.utils import timezone

from . import roads

MOVING = ("in_transit",)
LATE_WORTH_TELLING = 60  # minutes


def when(seconds):
    return None if seconds is None else datetime.fromtimestamp(seconds, roads.LAGOS)


def blocks_for(business, now=None):
    from ..models import RoadReport

    out = {}
    for r in RoadReport.open_now(business, now):
        out.setdefault(r.road, []).append((r.spot, r.opens_at.timestamp() if r.opens_at else None))
    return out


def ends(shipment):
    """(from town, to town) as numbers on the map. Either is None when the address is not in a town we know."""
    city = roads.net().city
    return city.get(roads.place(shipment.origin)), city.get(roads.place(shipment.destination))


def begin(shipment, now=None):
    """Sets a shipment moving. Returns False when its addresses are not on the map."""
    now = now or timezone.now()
    a, b = ends(shipment)
    if a is None or b is None:
        return False
    shipment.journey = roads.start_journey(a, b, now.timestamp(), blocks_for(shipment.business, now))
    shipment.estimated_delivery = when(shipment.journey["eta"])
    return True


def quote(origin, destination, due=None, business=None, now=None):
    """What a trip would take if it left now, and the latest it can leave to arrive by `due`."""
    now = now or timezone.now()
    city = roads.net().city
    a, b = city.get(roads.place(origin)), city.get(roads.place(destination))
    if a is None or b is None:
        return {"ok": False, "missing": "origin" if a is None else "destination"}
    blocks = blocks_for(business, now) if business else {}
    j = roads.start_journey(a, b, now.timestamp(), blocks)
    out = {"ok": True, "from": roads.net().nodes[a][2], "to": roads.net().nodes[b][2], "journey": j}
    if due:
        out["leave_by"] = roads.leave_by(a, b, due.timestamp(), blocks)
    return out


def roads_changed(business, now=None):
    """Every truck of a business looks at the roads again. Returns what each driver did, most delayed first."""
    from ..models import Shipment, StatusUpdate

    now = now or timezone.now()
    blocks, did = blocks_for(business, now), []
    with transaction.atomic():
        for s in Shipment.objects.select_for_update().filter(business=business, status__in=MOVING, journey__isnull=False):
            new, what = roads.reroute(s.journey, now.timestamp(), blocks)
            if not what:
                continue
            s.journey, s.estimated_delivery = new, when(new["eta"])
            s.save(update_fields=["journey", "estimated_delivery", "updated_at"])
            StatusUpdate.objects.create(shipment=s, status=s.status, note=what["text"], location=position(s, now)["near"])
            did.append({"id": s.pk, "tracking_number": s.tracking_number, "driver": s.driver_name, "eta": new["eta"], "late": is_late(s), **what})
            if what["did"] == "stuck" or (what["minutes"] or 0) >= LATE_WORTH_TELLING:
                from ..tasks import queue_shipment_notification
                transaction.on_commit(lambda pk=s.pk: queue_shipment_notification(pk, "shipment.delayed"))
    return sorted(did, key=lambda d: -(d["minutes"] if d["minutes"] is not None else 10**6))


def check_in(shipment, town, now=None):
    """The driver says where they are. The map, the arrival time and the history all follow."""
    from ..models import StatusUpdate

    now = now or timezone.now()
    city = roads.net().city.get(roads.place(town))
    if city is None or not shipment.journey or shipment.status not in MOVING:
        return False
    with transaction.atomic():
        shipment.journey = roads.check_in(shipment.journey, city, now.timestamp(), blocks_for(shipment.business, now))
        shipment.estimated_delivery = when(shipment.journey["eta"])
        shipment.save(update_fields=["journey", "estimated_delivery", "updated_at"])
        StatusUpdate.objects.create(shipment=shipment, status=shipment.status, location=roads.net().nodes[city][2], note="Driver checked in.")
    return True


def is_late(shipment):
    return bool(shipment.sla_due_at and shipment.status not in ("delivered", "failed") and (
        (shipment.estimated_delivery and shipment.estimated_delivery > shipment.sla_due_at)
        or (shipment.status in MOVING and shipment.journey and shipment.journey["eta"] is None)
        or timezone.now() > shipment.sla_due_at))


def position(shipment, now=None):
    """Where a moving shipment should be right now, in words and on the map."""
    j, t = shipment.journey, (now or timezone.now()).timestamp()
    if not j or shipment.status not in MOVING:
        return None
    p, n = roads.at(j, t), roads.net()
    near = n.near(p[1], p[2]) if p else n.nodes[j["from"]][2]
    stop = next((why for a, b, why in j["stops"] if a <= t < b), None)
    total = j["knots"][-1][1]
    state = "stuck" if j["eta"] is None else "there" if t >= j["eta"] else stop or "moving"
    say = {"stuck": f"Every road ahead is shut. Waiting near {near}.", "there": f"Should have reached {n.nodes[j['to']][2]} by now. Nobody has confirmed it.",
           "night": f"Parked for the night near {near}.", "wait": f"Waiting near {near} for the road to open.", "moving": f"Near {near}, moving."}[state]
    km = p[3] if p else 0
    return {"near": near, "state": state, "say": say, "km": round(km), "left": round(total - km), "share": round(100 * km / total) if total else 0}


def strip(j, now=None):
    """The trip as a list of towns and stops with times, for the road strip on the page."""
    if not j or not j["spans"]:
        return []
    t, n, out, done = (now or timezone.now()).timestamp(), roads.net(), [], 0
    knots = j["knots"]

    def at_km(km):
        for (t0, k0), (t1, k1) in zip(knots, knots[1:]):
            if km <= k1 + 1e-6:
                return t0 if k1 == k0 else t0 + (t1 - t0) * (km - k0) / (k1 - k0)
        return knots[-1][0]

    out.append({"kind": "town", "name": n.nodes[j["from"]][2], "t": j["start"], "km": 0})
    for road, f0, f1 in j["spans"]:
        done += abs(f1 - f0) * n.roads[road][2]
        name = n.nodes[n.roads[road][int(f1)]][2] if f1 in (0, 1) else ""
        if name:
            out.append({"kind": "town", "name": name, "t": at_km(done), "km": round(done)})
    for a, b, why in j["stops"]:
        p = roads.at(j, a + 1)
        out.append({"kind": why, "name": n.near(p[1], p[2]), "t": a, "until": b, "km": round(p[3])})
    order = {"town": 0, "night": 1, "wait": 1}
    out.sort(key=lambda s: (s["t"], order[s["kind"]]))
    if j["eta"] is None:
        out.append({"kind": "stuck", "name": n.nodes[j["to"]][2], "t": None, "km": None})
    for s in out:
        s["done"] = s["t"] is not None and s["t"] <= t
        s["at"], s["to"] = when(s["t"]), when(s.get("until"))
    return out


def ride_together(business):
    """Waiting parcels that could share one truck."""
    from ..models import Shipment

    waiting, city = {}, roads.net().city
    for s in Shipment.objects.filter(business=business, status__in=["pending", "picked_up"], route_code=""):
        a, b = ends(s)
        if a is not None and b is not None:
            waiting[s.pk] = (s, a, b)
    del city
    n, out = roads.net(), []
    for g in roads.share_trucks([(pk, a, b) for pk, (_, a, b) in waiting.items()]):
        out.append({"shipments": [waiting[k][0] for k in g["keys"]], "from": n.nodes[g["from"]][2], "stops": [n.nodes[c][2] for c in g["stops"]],
                    "km": g["km"], "apart": g["apart"], "saved": g["apart"] - g["km"]})
    return out
