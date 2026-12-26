import json
from datetime import datetime, timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import RoadReport, Shipment
from .services import journeys, roads

SIX = datetime(2026, 12, 26, 6, tzinfo=roads.LAGOS).timestamp()
HOUR = 3600


def town(name):
    return roads.net().city[name]


class RoadBrainTests(SimpleTestCase):
    def test_distances_are_close_to_the_real_roads(self):
        for a, b, real in [("Lagos", "Ibadan", 130), ("Lagos", "Abuja", 750), ("Abuja", "Kaduna", 200), ("Kano", "Maiduguri", 590), ("Onitsha", "Lagos", 460)]:
            self.assertAlmostEqual(roads.distance(town(a), town(b)), real, delta=real * 0.12, msg=f"{a} to {b}")

    def test_every_town_can_be_reached(self):
        for name in roads.net().city:
            if name != "Lagos":
                self.assertIsNotNone(roads.route(town("Lagos"), town(name), SIX, {}), name)

    def test_the_last_town_in_an_address_wins(self):
        for text, name in {"12 Ibadan Road, Ikeja": "Lagos", "Zoo Road, Kano": "Kano", "Ph": "Port Harcourt", "Benin": "Benin City", "KADUNA ": "Kaduna",
                           "Seattle, WA": None, "": None, "Lagosian Street": None, "Jos-Abuja road, Keffi": "Keffi"}.items():
            self.assertEqual(roads.place(text), name, text)

    def test_drivers_sleep_from_eight_to_five(self):
        self.assertEqual(roads.drive(SIX, HOUR), SIX + HOUR)
        self.assertEqual(roads.drive(SIX + 13 * HOUR, 2 * HOUR), SIX + 24 * HOUR)
        self.assertEqual(roads.drive(SIX + 18 * HOUR, HOUR), SIX + 24 * HOUR)

    def block_ahead(self, j, t, until=None):
        i, *_ = roads.at(j, t)
        return {j["spans"][i + 2][0]: [(0.5, until)]}

    def test_a_blocked_road_sends_the_truck_another_way(self):
        j = roads.start_journey(town("Lagos"), town("Kano"), SIX)
        t = SIX + 5 * HOUR
        blocks = self.block_ahead(j, t)
        new, what = roads.reroute(j, t, blocks)
        self.assertNotIn(next(iter(blocks)), [s[0] for s in new["spans"]])
        self.assertGreaterEqual(new["eta"], j["eta"])
        self.assertIn(what["did"], ("round", "back"))
        self.assertAlmostEqual(roads.at(new, t)[3], roads.at(j, t)[3], places=3, msg="the truck must not jump")
        self.assertAlmostEqual(roads.at(new, SIX + HOUR)[3], roads.at(j, SIX + HOUR)[3], places=3, msg="the past must not change")

    def test_waiting_wins_when_the_road_opens_soon(self):
        j = roads.start_journey(town("Lagos"), town("Kano"), SIX)
        t = SIX + 5 * HOUR
        i, *_ = roads.at(j, t)
        road, f0, f1 = j["spans"][i + 1]
        passes = next(k[0] for k in j["knots"] if k[1] >= sum(abs(b - a) * roads.net().roads[r][2] for r, a, b in j["spans"][:i + 1]))
        new, what = roads.reroute(j, t, {road: [(0.5, passes + 1.5 * HOUR)]})
        self.assertLessEqual(new["eta"] - j["eta"], 1.6 * HOUR + 9 * HOUR)
        self.assertTrue(what is None or what["did"] in ("wait", "round", "back"))

    def test_no_road_left_means_stuck_and_a_reopened_road_moves_it_again(self):
        j = roads.start_journey(town("Lagos"), town("Kano"), SIX)
        shut = {r: [(0.5, None)] for r, *_ in roads.net().touch[town("Kano")]}
        stuck, what = roads.reroute(j, SIX + 2 * HOUR, shut)
        self.assertIsNone(stuck["eta"])
        self.assertEqual(what["did"], "stuck")
        free, what = roads.reroute(stuck, SIX + 4 * HOUR, {})
        self.assertEqual(what["did"], "moving")
        self.assertGreater(free["eta"], j["eta"])

    def test_check_in_moves_the_truck_to_that_town(self):
        j = roads.start_journey(town("Lagos"), town("Kano"), SIX)
        t = SIX + 9 * HOUR
        new = roads.check_in(j, town("Ibadan"), t, {})
        i, road, f, km = roads.at(new, t)
        self.assertEqual(roads.net().near(road, f), "Ibadan")
        self.assertGreater(new["eta"], j["eta"])

    def test_leave_by_is_the_last_moment_that_still_works(self):
        a, b, due = town("Enugu"), town("Abuja"), SIX + 60 * HOUR
        latest = roads.leave_by(a, b, due)
        self.assertLessEqual(roads.start_journey(a, b, latest)["eta"], due)
        self.assertGreater(roads.start_journey(a, b, latest + 16 * HOUR)["eta"], due)
        self.assertIsNone(roads.leave_by(a, b, due, {r: [(0.5, None)] for r, *_ in roads.net().touch[b]}))

    def test_parcels_on_the_same_way_share_a_truck(self):
        L = town("Lagos")
        groups = roads.share_trucks([("a", L, town("Ibadan")), ("b", L, town("Kaduna")), ("c", L, town("Calabar")), ("d", town("Kano"), town("Jos")), ("e", L, town("Ilorin"))])
        self.assertEqual([set(g["keys"]) for g in groups], [{"a", "b", "e"}])
        self.assertLess(groups[0]["km"], groups[0]["apart"])


class RoadReportTests(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.user, self.other = users.create_user("a", "a@x.test", "pw-12345!"), users.create_user("b", "b@x.test", "pw-12345!")
        self.client.force_login(self.user)

    def send(self, user=None, **kw):
        s = Shipment.objects.create(user=user or self.user, recipient_name="Ada", recipient_phone="0803", origin="Ikeja, Lagos", destination="Zoo Road, Kano", status="picked_up", **kw)
        s.transition_to("in_transit")
        return Shipment.objects.get(pk=s.pk)

    def report(self, s, **kw):
        road, f0, f1 = s.journey["spans"][len(s.journey["spans"]) // 2]
        lon, lat = roads.net().point(road, 0.5)
        return self.client.post(reverse("road_report"), json.dumps({"lon": lon, "lat": lat, "kind": "flood", **kw}), content_type="application/json")

    def test_leaving_starts_the_trip_and_sets_the_arrival_time(self):
        s = self.send()
        self.assertAlmostEqual(s.estimated_delivery.timestamp(), s.journey["eta"], places=2)
        self.assertContains(self.client.get(reverse("shipment_detail", args=[s.pk])), "The road")
        self.assertContains(self.client.get(reverse("dashboard")), "1 on the road")

    def test_an_unknown_address_still_works_without_a_map(self):
        s = Shipment.objects.create(user=self.user, recipient_name="A", recipient_phone="1", origin="Seattle", destination="Denver", status="picked_up")
        s.transition_to("in_transit")
        self.assertIsNone(Shipment.objects.get(pk=s.pk).journey)
        self.assertContains(self.client.get(reverse("shipment_detail", args=[s.pk])), "Not on the map")

    def test_one_report_moves_my_trucks_and_nobody_elses(self):
        mine, theirs = self.send(recipient_email="ada@x.test"), self.send(self.other)
        with self.captureOnCommitCallbacks(execute=True):
            data = self.report(mine).json()
        self.assertEqual([d["id"] for d in data["did"]], [mine.pk])
        after = Shipment.objects.get(pk=mine.pk)
        self.assertNotEqual(after.journey["spans"], mine.journey["spans"])
        self.assertEqual(after.history.last().note, data["did"][0]["text"])
        self.assertEqual(Shipment.objects.get(pk=theirs.pk).journey, theirs.journey)
        if data["did"][0]["minutes"] >= 60:
            self.assertIn("will be late", mail.outbox[-1].subject)

    def test_a_trip_that_starts_after_the_report_avoids_the_road(self):
        road = RoadReport.objects.get(pk=self.report(self.send()).json()["report"]["id"]).road
        self.assertNotIn(road, [s[0] for s in self.send().journey["spans"]])

    def test_opening_the_road_gives_the_time_back(self):
        s = self.send()
        rid = self.report(s).json()["report"]["id"]
        self.client.post(reverse("road_open", args=[rid]))
        self.assertLess(abs(Shipment.objects.get(pk=s.pk).journey["eta"] - s.journey["eta"]), 120)
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(reverse("road_open", args=[rid])).status_code, 404)

    def test_bad_reports_are_refused(self):
        for body in ({}, {"lon": 3, "lat": 50, "kind": "flood"}, {"lon": 7.4, "lat": 9, "kind": "aliens"}, {"lon": 7.4, "lat": 9, "kind": "flood", "hours": -4}, {"lon": "nan", "lat": "nan", "kind": "flood"}):
            self.assertEqual(self.client.post(reverse("road_report"), json.dumps(body), content_type="application/json").status_code, 400, body)
        self.assertEqual(RoadReport.objects.count(), 0)

    def test_reports_end_by_themselves(self):
        s = self.send()
        self.report(s, hours=3)
        business = self.user.profile.business
        self.assertEqual(RoadReport.open_now(business).count(), 1)
        self.assertEqual(RoadReport.open_now(business, timezone.now() + timedelta(hours=4)).count(), 0)

    def test_check_in_and_its_limits(self):
        s = self.send()
        self.client.post(reverse("shipment_check_in", args=[s.pk]), {"town": "Ilorin"})
        s.refresh_from_db()
        self.assertEqual(journeys.position(s)["near"], "Ilorin")
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(reverse("shipment_check_in", args=[s.pk]), {"town": "Jos"}).status_code, 404)

    def test_the_public_page_shows_the_road_but_no_private_details(self):
        s = self.send(description="Gold", driver_name="Musa")
        self.client.logout()
        page = self.client.get(reverse("public_tracking"), {"tracking_number": s.tracking_number}).content.decode()
        self.assertIn("Arrives", page)
        for secret in ("Ada", "0803", "Gold", "Musa", s.delivery_pin_raw + "<"):
            self.assertNotIn(secret, page)

    def test_quote_and_ride_together(self):
        q = self.client.get(reverse("shipment_quote"), {"from": "Yaba, Lagos", "to": "Jos", "due": (timezone.now() + timedelta(days=5)).isoformat()}).json()
        self.assertEqual((q["from"], q["to"]), ("Lagos", "Jos"))
        self.assertGreater(q["leave_by"], timezone.now().timestamp())
        self.assertEqual(self.client.get(reverse("shipment_quote"), {"from": "Lagos", "to": "Paris"}).json()["missing"], "destination")
        ids = [Shipment.objects.create(user=self.user, recipient_name=c, recipient_phone="1", origin="Lagos", destination=c).pk for c in ("Ibadan", "Ilorin")]
        self.assertContains(self.client.get(reverse("dashboard")), "2 parcels can share a truck")
        self.client.post(reverse("ride_together"), {"shipment": ids})
        self.assertEqual(set(Shipment.objects.filter(pk__in=ids).values_list("route_code", flat=True)), {"Truck 1"})

    @override_settings(DEMO_MODE=True)
    def test_the_sample_depot_opens_with_one_press(self):
        from django.core.management import call_command
        call_command("seed_demo", stdout=open("/dev/null", "w"))
        self.client.logout()
        page = self.client.post(reverse("enter_demo"), follow=True)
        self.assertContains(page, "8 on the road")
        for name in ("shipments_list", "shipment_create", "barcode_scanner", "shipment_import_create"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        for pk in range(1, 17):
            self.assertEqual(self.client.get(reverse("shipment_detail", args=[pk])).status_code, 200)

    @override_settings(DEMO_MODE=False, DEBUG=False)
    def test_the_sample_depot_is_shut_on_a_real_site(self):
        self.assertEqual(self.client.post(reverse("enter_demo")).status_code, 404)
