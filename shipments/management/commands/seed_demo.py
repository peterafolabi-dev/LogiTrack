from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from shipments.models import RoadReport, Shipment, StatusUpdate
from shipments.services import journeys, roads

# id, tracking number, status, who, phone, from, to, what, driver, hours since it left (or was booked), hours after arrival that was promised
PARCELS = [
    (1, "LAGKAN2026", "in_transit", "Hauwa Bello", "0803 555 0101", "Apapa, Lagos", "Zoo Road, Kano", "Two chest freezers", "Musa", 14, 5),
    (2, "LAGMAD2026", "in_transit", "Bukar Kolo", "0803 555 0102", "Ikeja, Lagos", "Baga Road, Maiduguri", "Solar panels", "Sunday", 20, 10),
    (3, "PHCABJ2026", "in_transit", "Chioma Eze", "0803 555 0103", "Trans Amadi, Port Harcourt", "Wuse 2, Abuja", "Office chairs", "Emeka", 5, 4),
    (4, "ABAJOS2026", "in_transit", "Pam Dung", "0803 555 0104", "Ariaria Market, Aba", "Terminus, Jos", "Shoes, 14 cartons", "Ikenna", 7, 12),
    (5, "KANENU2026", "in_transit", "Obinna Ude", "0803 555 0105", "Sabon Gari, Kano", "Ogbete Market, Enugu", "Onions and dried pepper", "Ibrahim", 8, -3),
    (6, "SOKLAG2026", "in_transit", "Tunde Alabi", "0803 555 0106", "Sokoto", "Mile 12, Lagos", "Leather", "Garba", 10, 8),
    (7, "CALMIN2026", "in_transit", "Zainab Musa", "0803 555 0107", "Watt Market, Calabar", "Bosso, Minna", "Palm oil", "Effiong", 13, 6),
    (8, "BENYOL2026", "in_transit", "Fatima Ahmed", "0803 555 0108", "Ring Road, Benin City", "Jimeta, Yola", "Rubber parts", "Osaze", 10, 9),
    (9, "LAGIBA2026", "pending", "Segun Ojo", "0803 555 0109", "Yaba, Lagos", "Bodija, Ibadan", "Textbooks", "", 3, 30),
    (10, "LAGILR2026", "pending", "Aisha Lawal", "0803 555 0110", "Yaba, Lagos", "Tanke, Ilorin", "Laptops", "", 2, 40),
    (11, "LAGKAD2026", "picked_up", "Yakubu Danjuma", "0803 555 0111", "Yaba, Lagos", "Barnawa, Kaduna", "Generator", "", 5, 50),
    (12, "ENUOWE2026", "pending", "Ngozi Okafor", "0803 555 0112", "Coal Camp, Enugu", "Wetheral Road, Owerri", "Wedding decorations", "", 1, 26),
    (13, "LAGBEN2026", "out_for_delivery", "Efe Osagie", "0803 555 0113", "Apapa, Lagos", "Sapele Road, Benin City", "Washing machine", "Lucky", 20, 6),
    (14, "IBAAKU2026", "delivered", "Kemi Ade", "0803 555 0114", "Dugbe, Ibadan", "Alagbaka, Akure", "Sewing machine", "Lucky", 40, 0),
    (15, "KADKAT2026", "delivered", "Sani Umar", "0803 555 0115", "Kaduna", "Katsina", "Rice, 20 bags", "Garba", 50, 0),
    (16, "ONIWAR2026", "failed", "Ese Oghene", "0803 555 0116", "Main Market, Onitsha", "Effurun, Warri", "Phone parts", "Emeka", 45, 0),
]


def base_time():
    """Counts from the last full three hours, so that every server of the demo shows the same trucks in the same places."""
    now = timezone.now()
    return now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=now.hour % 3)


def fill(user, fixed_ids=True):
    business = user.profile.get_or_create_business()
    base, made = base_time(), 0
    for pk, number, status, who, phone, origin, dest, what, driver, ago, slack in PARCELS:
        left = base - timedelta(hours=ago)
        while not 6 <= timezone.localtime(left).hour < 17:  # trucks leave in daylight
            left -= timedelta(hours=1)
        s = Shipment(user=user, business=business, tracking_number=number if fixed_ids else Shipment.generate_unique_tracking_number(), recipient_name=who,
                     recipient_phone=phone, origin=origin, destination=dest, description=what, driver_name=driver, status="pending", created_at=left - timedelta(hours=4))
        if fixed_ids:
            s.pk = pk
        s.set_delivery_pin(f"{1000 + pk * 7}")
        a, b = journeys.ends(s)
        j = roads.start_journey(a, b, left.timestamp())
        s.sla_due_at = journeys.when(j["eta"]) + timedelta(hours=slack) if status == "in_transit" else base + timedelta(hours=slack or 1)
        s.status = status
        if status == "in_transit":
            s.journey, s.estimated_delivery = j, journeys.when(j["eta"])
        if status == "failed":
            s.failure_reason = "customer_unavailable"
        s.save(force_insert=fixed_ids)
        steps = [("pending", s.created_at, origin), ("picked_up", left - timedelta(hours=1), origin), ("in_transit", left, origin)]
        order = ["pending", "picked_up", "in_transit", "out_for_delivery", "delivered"]
        reach = order.index(status) if status in order else 3
        steps = steps[:reach + 1]
        if reach >= 3:
            steps.append(("out_for_delivery", left + timedelta(hours=14), dest))
        if status in ("delivered", "failed"):
            steps.append((status, left + timedelta(hours=16), dest))
        for state, at, where in steps:
            StatusUpdate.objects.create(shipment=s, status=state, location=where, created_at=min(at, timezone.now()), failure_reason=s.failure_reason if state == "failed" else "")
        made += 1
    return made


def refresh(user):
    """Puts the demo back to how it started, with the trucks where they should be today."""
    business = user.profile.get_or_create_business()
    Shipment.objects.filter(business=business).delete()
    RoadReport.objects.filter(business=business).delete()
    return fill(user)


class Command(BaseCommand):
    help = "Create the demo account and its shipments"

    def handle(self, *args, **options):
        user, _ = get_user_model().objects.get_or_create(username="demo", defaults={"email": "demo@logitrack.local"})
        user.set_password("demo12345")
        user.save()
        business = user.profile.get_or_create_business()
        business.name = user.profile.business_name = "Niger Bridge Haulage"
        business.save()
        user.profile.save()
        self.stdout.write(self.style.SUCCESS(f"Demo ready with {refresh(user)} shipments."))
