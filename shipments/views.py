import json
import csv
from urllib.parse import urlsplit

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.core.exceptions import ValidationError
from django.http import Http404
from django import forms
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Max, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST
from django_ratelimit.decorators import ratelimit
from django.db import connection
from django.conf import settings
import redis

from .forms import (
    DeliveryPreferenceForm,
    ProfileSettingsForm,
    ShipmentForm,
    ShipmentImportUploadForm,
    ShipmentStatusForm,
    SignUpForm,
)
from .models import (
    Business,
    DeliveryPreferenceRequest,
    RoadReport,
    Shipment,
    ShipmentImportBatch,
    StatusUpdate,
    WebhookDeliveryLog,
    STATUS_CHOICES,
)
from .services import journeys, roads
from .services.labels import generate_thermal_label_pdf

ON_THE_WAY = ["pending", "picked_up", "in_transit", "out_for_delivery"]


def truck(shipment, private=True):
    """One moving shipment for the map. The public tracking page leaves out names and phone numbers."""
    out = {"id": shipment.pk, "tn": shipment.tracking_number, "j": shipment.journey, "late": journeys.is_late(shipment)}
    if private:
        out.update(who=shipment.recipient_name, driver=shipment.driver_name, url=reverse("shipment_detail", args=[shipment.pk]),
                   due=shipment.sla_due_at.timestamp() if shipment.sla_due_at else None)
    return out


def report_json(report):
    return {"id": report.pk, "road": report.road, "f": report.spot, "kind": report.kind, "name": str(report),
            "until": report.opens_at.timestamp() if report.opens_at else None}


def map_data(business):
    moving = Shipment.objects.filter(business=business, status="in_transit", journey__isnull=False).order_by("pk")
    return {"trucks": [truck(s) for s in moving], "reports": [report_json(r) for r in RoadReport.open_now(business)]}


def landing(request):
    return render(request, "landing.html", {"towns": sorted(roads.net().city)})


@require_POST
def enter_demo(request):
    """Signs a visitor in to the shared sample depot. Its trucks are put back in place every few hours."""
    if not (settings.DEMO_MODE or settings.DEBUG):
        raise Http404
    from django.contrib.auth import get_user_model

    from .management.commands.seed_demo import base_time, refresh

    user = get_object_or_404(get_user_model(), username="demo")
    first = Shipment.objects.filter(business=user.profile.get_or_create_business(), pk=1).first()
    if not first or not first.journey or timezone.localtime(first.updated_at) < base_time():
        refresh(user)
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return redirect("dashboard")


def system_status(request):
    """Show a small, user-safe status page for the app's core dependencies."""
    services = {"Application": True, "Database": False, "Background queue": False}
    try:
        connection.ensure_connection()
        services["Database"] = True
    except Exception:
        pass
    if settings.CELERY_TASK_ALWAYS_EAGER:
        services["Background queue"] = True  # jobs run at once, inside the request
        return render(request, "status.html", {"services": services, "all_operational": all(services.values())})
    try:
        redis.Redis.from_url(settings.REDIS_URL, socket_connect_timeout=1, socket_timeout=1).ping()
        services["Background queue"] = True
    except Exception:
        pass
    return render(request, "status.html", {"services": services, "all_operational": all(services.values())})


def signup_view(request):
    if request.method == "POST":
        form = SignUpForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Account created successfully.")
            return redirect("dashboard")
    else:
        form = SignUpForm()
    return render(request, "auth/signup.html", {"form": form})


def login_view(request):
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password")
        if "@" in username:
            from django.contrib.auth import get_user_model

            account = get_user_model().objects.filter(email__iexact=username).first()
            if account:
                username = account.get_username()
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            request.session.set_expiry(60 * 60 * 24 * 30 if request.POST.get("remember_device") else 0)
            return redirect("dashboard")
        messages.error(request, "Wrong name or password.")
    return render(request, "auth/login.html")


@login_required
def logout_view(request):
    logout(request)
    return redirect("landing")


@login_required
def dashboard(request):
    business = request.user.profile.get_or_create_business()
    mine = Shipment.objects.filter(business=business)
    counts = {row["status"]: row["total"] for row in mine.values("status").annotate(total=Count("id"))}
    now, moving, attention = timezone.now(), [], []
    for s in mine.filter(status__in=ON_THE_WAY).order_by("estimated_delivery", "pk"):
        s.where, s.late = journeys.position(s, now), journeys.is_late(s)
        if s.where:
            moving.append(s)
        if s.late or (s.where and s.where["state"] in ("stuck", "there")):
            attention.append(s)
    finished = counts.get("delivered", 0) + counts.get("failed", 0)
    return render(request, "dashboard.html", {
        "map_data": map_data(business), "counts": counts, "total": sum(counts.values()), "moving": moving, "attention": attention,
        "waiting": counts.get("pending", 0) + counts.get("picked_up", 0), "failed": mine.filter(status="failed").order_by("-updated_at")[:5],
        "together": journeys.ride_together(business), "reports": RoadReport.open_now(business), "kinds": RoadReport.KINDS,
        "delivered_share": round(100 * counts.get("delivered", 0) / finished) if finished else None, "finished": finished,
    })


@login_required
@require_POST
def road_report(request):
    """Someone says a road is blocked. Answers with what every driver on the road will do about it."""
    business = request.user.profile.get_or_create_business()
    try:
        data = json.loads(request.body)
        lon, lat = float(data["lon"]), float(data["lat"])
        hours = float(data["hours"]) if data.get("hours") else None
    except (ValueError, KeyError, TypeError):
        return JsonResponse({"message": "Tap a road on the map first."}, status=400)
    road, spot, away = roads.net().snap(lon, lat)
    if not away < 40 or data.get("kind") not in dict(RoadReport.KINDS) or (hours is not None and not 0 < hours <= 24 * 90):
        return JsonResponse({"message": "Tap a road on the map first."}, status=400)
    report = RoadReport.objects.create(
        business=business, reported_by=request.user, road=road, spot=min(0.98, max(0.02, spot)), near=roads.net().near(road, spot),
        kind=data["kind"], opens_at=timezone.now() + timezone.timedelta(hours=hours) if hours else None)
    return JsonResponse({"report": report_json(report), "did": journeys.roads_changed(business), "map": map_data(business)})


@login_required
@require_POST
def road_open(request, pk):
    business = request.user.profile.get_or_create_business()
    report = get_object_or_404(RoadReport, pk=pk, business=business)
    if not report.opened_at:
        report.opened_at = timezone.now()
        report.save(update_fields=["opened_at"])
    return JsonResponse({"did": journeys.roads_changed(business), "map": map_data(business)})


@login_required
@require_POST
def shipment_check_in(request, pk):
    shipment = get_object_or_404(Shipment, pk=pk, business=request.user.profile.get_or_create_business())
    town = request.POST.get("town", "")
    if journeys.check_in(shipment, town):
        messages.success(request, f"Checked in at {roads.place(town)}. The arrival time is worked out again from there.")
    else:
        messages.error(request, "That town is not on the map. Pick one from the list.")
    return redirect("shipment_detail", pk=pk)


@login_required
@require_POST
def ride_together(request):
    """Puts waiting parcels on one truck."""
    business = request.user.profile.get_or_create_business()
    picked = Shipment.objects.filter(business=business, pk__in=[k for k in request.POST.getlist("shipment") if k.isdigit()], status__in=["pending", "picked_up"])
    if picked.count() > 1:
        used = set(Shipment.objects.filter(business=business).values_list("route_code", flat=True))
        name = next(f"Truck {i}" for i in range(1, len(used) + 2) if f"Truck {i}" not in used)
        messages.success(request, f"{picked.update(route_code=name)} parcels are now on {name}.")
    return redirect("dashboard")


@login_required
def shipment_quote(request):
    """How long a trip would take, for the new shipment page."""
    due = None
    if request.GET.get("due"):
        parsed = parse_datetime(request.GET["due"])
        due = timezone.make_aware(parsed) if parsed and timezone.is_naive(parsed) else parsed
    q = journeys.quote(request.GET.get("from", ""), request.GET.get("to", ""), due, request.user.profile.get_or_create_business())
    return JsonResponse(q)


@login_required
def shipments_list(request):
    business = request.user.profile.get_or_create_business()
    queryset = Shipment.objects.filter(business=business)
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "").strip()
    carrier = request.GET.get("carrier", "").strip()
    route_code = request.GET.get("route", "").strip()
    driver_name = request.GET.get("driver", "").strip()
    dispatch_priority = request.GET.get("priority", "").strip()
    date_range = request.GET.get("range", "").strip()
    attention = request.GET.get("attention", "").strip()
    if query:
        queryset = queryset.filter(
            Q(recipient_name__icontains=query)
            | Q(tracking_number__icontains=query)
            | Q(destination__icontains=query)
            | Q(origin__icontains=query)
            | Q(carrier__icontains=query)
        )
    if status and status in dict(STATUS_CHOICES):
        queryset = queryset.filter(status=status)
    if carrier:
        queryset = queryset.filter(carrier=carrier)
    if route_code:
        queryset = queryset.filter(route_code__icontains=route_code)
    if driver_name:
        queryset = queryset.filter(driver_name__icontains=driver_name)
    if dispatch_priority and dispatch_priority in {"standard", "priority", "rush"}:
        queryset = queryset.filter(dispatch_priority=dispatch_priority)
    if date_range == "24h":
        queryset = queryset.filter(created_at__gte=timezone.now() - timezone.timedelta(hours=24))
    elif date_range == "7d":
        queryset = queryset.filter(created_at__gte=timezone.now() - timezone.timedelta(days=7))
    if attention == "sla_risk":
        queryset = queryset.filter(
            status__in=["pending", "picked_up", "in_transit", "out_for_delivery"],
            sla_due_at__lt=timezone.now() + timezone.timedelta(hours=2),
        )

    if request.GET.get("export") in {"csv", "json"}:
        rows = queryset.order_by("-created_at")
        if request.GET["export"] == "json":
            response = JsonResponse(
                [
                    {
                        "tracking_number": shipment.tracking_number,
                        "recipient": shipment.recipient_name,
                        "origin": shipment.origin,
                        "destination": shipment.destination,
                        "status": shipment.status,
                        "carrier": shipment.carrier,
                        "estimated_delivery": shipment.estimated_delivery.isoformat() if shipment.estimated_delivery else None,
                    }
                    for shipment in rows
                ],
                safe=False,
            )
            response["Content-Disposition"] = 'attachment; filename="logitrack-manifest.json"'
            return response
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="logitrack-manifest.csv"'
        writer = csv.writer(response)
        writer.writerow(["Tracking ID", "Recipient", "Origin", "Destination", "Status", "Carrier", "Estimated delivery"])
        for shipment in rows:
            writer.writerow([
                shipment.tracking_number,
                shipment.recipient_name,
                shipment.origin,
                shipment.destination,
                shipment.get_status_display(),
                shipment.carrier,
                shipment.estimated_delivery.isoformat() if shipment.estimated_delivery else "",
            ])
        return response

    status_counts = {
        entry["status"]: entry["total"]
        for entry in Shipment.objects.filter(business=business).values("status").annotate(total=Count("id"))
    }
    paginator = Paginator(queryset.select_related("user"), 25)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)
    return render(
        request,
        "shipments/list.html",
        {
            "page_obj": page_obj,
            "query": query,
            "status": status,
            "carrier": carrier,
            "route_code": route_code,
            "driver_name": driver_name,
            "dispatch_priority": dispatch_priority,
            "date_range": date_range,
            "status_counts": status_counts,
            "shipment_status_choices": STATUS_CHOICES,
            "carriers": Shipment.objects.filter(business=business).values_list("carrier", flat=True).distinct().order_by("carrier"),
            "route_codes": Shipment.objects.filter(business=business).exclude(route_code="").values_list("route_code", flat=True).distinct().order_by("route_code"),
            "drivers": Shipment.objects.filter(business=business).exclude(driver_name="").values_list("driver_name", flat=True).distinct().order_by("driver_name"),
            "total_count": Shipment.objects.filter(business=business).count(),
        },
    )


@login_required
@require_POST
def populate_demo_telemetry(request):
    business = request.user.profile.get_or_create_business()
    from .management.commands.seed_demo import fill

    count = fill(request.user, fixed_ids=False)
    messages.success(request, f"{count} sample shipments added.")
    return redirect("dashboard")


@login_required
def shipment_detail(request, pk):
    business = request.user.profile.get_or_create_business()
    shipment = get_object_or_404(Shipment, pk=pk, business=business)
    status_form = ShipmentStatusForm(shipment)

    if request.method == "POST":
        status_form = ShipmentStatusForm(shipment, request.POST, request.FILES)
        if status_form.is_valid():
            try:
                recipient_sig = status_form.get_signature_file()
                delivery_photo = status_form.cleaned_data.get("delivery_photo")
                delivery_lat = status_form.cleaned_data.get("delivery_lat")
                delivery_lng = status_form.cleaned_data.get("delivery_lng")
                delivery_pin = status_form.cleaned_data.get("delivery_pin")
                failure_reason = status_form.cleaned_data.get("failure_reason", "")

                shipment.transition_to(
                    status_form.cleaned_data["status"],
                    location=status_form.cleaned_data.get("location", ""),
                    note=status_form.cleaned_data.get("note", ""),
                    recipient_signature=recipient_sig,
                    delivery_photo=delivery_photo,
                    delivery_lat=delivery_lat,
                    delivery_lng=delivery_lng,
                    delivery_pin=delivery_pin,
                    failure_reason=failure_reason,
                )
                messages.success(request, f"Saved. This shipment is now: {shipment.get_status_display().lower()}.")
                return redirect("shipment_detail", pk=shipment.pk)
            except ValidationError as err:
                status_form.add_error(None, err.message if hasattr(err, "message") else str(err))

    return render(
        request,
        "shipments/detail.html",
        {
            "shipment": shipment,
            "status_form": status_form,
            "delivery_preference_request": getattr(shipment, "delivery_preference_request", None),
            "history": list(shipment.history.order_by("-created_at")),
            "late": journeys.is_late(shipment),
            "where": journeys.position(shipment),
            "strip": journeys.strip(shipment.journey),
            "map_data": {"trucks": [truck(shipment)], "reports": map_data(business)["reports"]} if shipment.status == "in_transit" and shipment.journey else None,
            "towns": sorted(roads.net().city),
        },
    )


@login_required
def shipment_edit(request, pk):
    business = request.user.profile.get_or_create_business()
    shipment = get_object_or_404(Shipment, pk=pk, business=business)
    if request.method == "POST":
        form = ShipmentForm(request.POST, instance=shipment)
        if form.is_valid():
            form.save()
            messages.success(request, "Shipment details updated.")
            return redirect("shipment_detail", pk=shipment.pk)
    else:
        form = ShipmentForm(instance=shipment)
    return render(request, "shipments/form.html", {"form": form, "shipment": shipment, "editing": True, "towns": sorted(roads.net().city)})


@login_required
def shipment_create(request):
    business = request.user.profile.get_or_create_business()
    if request.method == "POST":
        form = ShipmentForm(request.POST)
        if form.is_valid():
            shipment = form.save(commit=False)
            shipment.user = request.user
            shipment.business = business
            shipment.save()
            messages.success(request, f"Shipment saved. The delivery PIN is {shipment.delivery_pin_raw}.")
            return redirect("shipment_detail", pk=shipment.pk)
    else:
        form = ShipmentForm()
    return render(request, "shipments/form.html", {"form": form, "shipment": None, "editing": False, "towns": sorted(roads.net().city)})


@login_required
def shipment_import_create(request):
    business = request.user.profile.get_or_create_business()
    if request.method == "POST":
        form = ShipmentImportUploadForm(request.POST, request.FILES)
        if form.is_valid():
            batch = ShipmentImportBatch.objects.create(
                business=business,
                user=request.user,
                source_file=form.cleaned_data["csv_file"],
            )
            from .tasks import validate_shipment_import_task

            transaction.on_commit(lambda: validate_shipment_import_task.delay(batch.pk))
            messages.success(request, "CSV uploaded. Validation is running in the background.")
            return redirect("shipment_import_detail", pk=batch.pk)
    else:
        form = ShipmentImportUploadForm()

    recent_imports = ShipmentImportBatch.objects.filter(business=business)[:10]
    return render(
        request,
        "shipments/import.html",
        {"form": form, "recent_imports": recent_imports},
    )


@login_required
def shipment_import_template(request):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="logitrack-shipment-import-template.csv"'
    writer = csv.writer(response)
    writer.writerow([
        "customer_reference",
        "recipient_name",
        "recipient_phone",
        "recipient_email",
        "origin",
        "destination",
        "carrier",
        "estimated_delivery",
        "description",
    ])
    return response


@login_required
def shipment_import_detail(request, pk):
    business = request.user.profile.get_or_create_business()
    batch = get_object_or_404(ShipmentImportBatch, pk=pk, business=business)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "confirm" and batch.status == "ready" and batch.valid_rows:
            with transaction.atomic():
                batch.status = "queued"
                batch.save(update_fields=["status", "updated_at"])
                from .tasks import process_shipment_import_task

                transaction.on_commit(lambda: process_shipment_import_task.delay(batch.pk))
            messages.success(request, "Valid rows queued for shipment creation.")
        elif (
            action == "retry_failed"
            and batch.status in {"completed_with_errors", "failed"}
            and batch.rows.filter(status__in=["failed", "pending"]).exists()
        ):
            with transaction.atomic():
                batch.rows.filter(status="failed").update(status="pending", error_message="")
                batch.status = "queued"
                batch.save(update_fields=["status", "updated_at"])
                from .tasks import process_shipment_import_task

                transaction.on_commit(lambda: process_shipment_import_task.delay(batch.pk))
            messages.success(request, "Failed rows queued for retry.")
        else:
            messages.error(request, "This import cannot perform that action in its current state.")
        return redirect("shipment_import_detail", pk=batch.pk)

    page_obj = Paginator(batch.rows.select_related("shipment"), 50).get_page(request.GET.get("page"))
    retryable_rows = batch.rows.filter(status__in=["failed", "pending"]).count()
    return render(
        request,
        "shipments/import_detail.html",
        {"batch": batch, "page_obj": page_obj, "retryable_rows": retryable_rows},
    )


@login_required
def shipment_label_pdf(request, pk):
    """
    Renders standard 4x6-inch thermal shipping label PDF.
    """
    business = request.user.profile.get_or_create_business()
    shipment = get_object_or_404(Shipment, pk=pk, business=business)
    public_url = request.build_absolute_uri(reverse("public_tracking")) + f"?tracking_number={shipment.tracking_number}"
    
    pdf_bytes = generate_thermal_label_pdf(shipment, public_url)
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    disposition = "attachment" if request.GET.get("download") else "inline"
    response["Content-Disposition"] = f'{disposition}; filename="label-{shipment.tracking_number}.pdf"'
    return response


@login_required
def barcode_scanner_view(request):
    """
    Dispatch scanner console for continuous camera barcode/QR scanning.
    """
    business = request.user.profile.get_or_create_business()
    return render(
        request,
        "shipments/scanner.html",
        {
            "business": business,
            "status_choices": [
                ("in_transit", "In Transit"),
                ("out_for_delivery", "Out For Delivery"),
                ("picked_up", "Picked Up"),
            ],
        },
    )


@login_required
@require_POST
def batch_update_api(request):
    """
    Asynchronous batch dispatcher updating multiple scanned shipments simultaneously.
    Strictly scoped to user's business tenant.
    """
    business = request.user.profile.get_or_create_business()
    try:
        payload = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "invalid_json", "message": "Malformed JSON payload."}, status=400)

    tracking_numbers = payload.get("tracking_numbers", [])
    target_status = payload.get("status")
    location = payload.get("location", "").strip()
    note = payload.get("note", "").strip()

    if not tracking_numbers:
        return JsonResponse({"error": "empty_batch", "message": "No tracking numbers provided."}, status=400)

    if target_status not in dict(STATUS_CHOICES):
        return JsonResponse({"error": "invalid_status", "message": f"Invalid status: {target_status}"}, status=400)

    updated = []
    failed = []

    # Filter strictly by business tenant
    shipments = Shipment.objects.filter(business=business, tracking_number__in=tracking_numbers)
    found_numbers = {s.tracking_number for s in shipments}

    for num in tracking_numbers:
        if num not in found_numbers:
            failed.append({"tracking_number": num, "reason": "No shipment has this number."})

    for shipment in shipments:
        if not shipment.can_transition(shipment.status, target_status):
            failed.append({
                "tracking_number": shipment.tracking_number,
                "reason": f"Cannot go from {shipment.get_status_display().lower()} to {dict(STATUS_CHOICES)[target_status].lower()}.",
            })
            continue

        try:
            with transaction.atomic():
                shipment.transition_to(
                    target_status,
                    location=location,
                    note=note or "Scanned.",
                )
            updated.append(shipment.tracking_number)
        except Exception as exc:
            failed.append({"tracking_number": shipment.tracking_number, "reason": str(exc)})

    return JsonResponse({
        "success": True,
        "target_status": target_status,
        "updated_count": len(updated),
        "updated": updated,
        "failed_count": len(failed),
        "failed": failed,
    })


@login_required
def profile_view(request):
    tabs = [("general", "Company"), ("notifications", "Emails"), ("api", "Webhook"), ("security", "Password")]
    profile = request.user.profile
    business = profile.get_or_create_business()
    active_tab = request.GET.get("tab", "general")
    if request.method == "POST":
        active_tab = request.POST.get("tab", "general")
        if active_tab == "security":
            password_form = PasswordChangeForm(request.user, request.POST)
            if password_form.is_valid():
                user = password_form.save()
                update_session_auth_hash(request, user)
                messages.success(request, "Password updated successfully.")
                return redirect(f"{reverse('profile')}?tab=security")
            return render(request, "profile.html", {
                "active_tab": active_tab,
        "tabs": tabs,
                "settings_form": ProfileSettingsForm(instance=profile),
                "password_form": password_form,
                "business": business,
                "webhook_logs": business.webhook_logs.all()[:15],
            })
        if active_tab == "api":
            try:
                endpoint = forms.URLField(required=False).clean(request.POST.get("webhook_url", "").strip())
            except ValidationError:
                messages.error(request, "Enter a valid HTTPS webhook URL.")
                return redirect(f"{reverse('profile')}?tab=api")
            if endpoint and urlsplit(endpoint).scheme != "https":
                messages.error(request, "Webhook endpoints must use HTTPS.")
                return redirect(f"{reverse('profile')}?tab=api")
            allowed_events = {
                "shipment.created",
                "shipment.in_transit",
                "shipment.delivered",
                "shipment.exception",
            }
            events = request.POST.getlist("webhook_events")
            if not set(events).issubset(allowed_events):
                messages.error(request, "Select only supported shipment webhook events.")
                return redirect(f"{reverse('profile')}?tab=api")

            # Update business and profile
            business.webhook_url = endpoint
            business.webhook_events = events
            business.save(update_fields=["webhook_url", "webhook_events"])

            profile.webhook_url = endpoint
            profile.webhook_events = events
            profile.save(update_fields=["webhook_url", "webhook_events"])

            messages.success(request, "Webhook saved.")
            return redirect(f"{reverse('profile')}?tab=api")

        if active_tab == "notifications":
            business.email_notifications_enabled = request.POST.get("email_notifications_enabled") == "on"
            business.sms_notifications_enabled = request.POST.get("sms_notifications_enabled") == "on"
            business.notify_on_status_change = request.POST.get("notify_on_status_change") == "on"
            business.notify_on_exception = request.POST.get("notify_on_exception") == "on"
            try:
                business.delivery_reminder_hours = max(1, int(request.POST.get("delivery_reminder_hours", business.delivery_reminder_hours)))
            except ValueError:
                business.delivery_reminder_hours = 24
            business.save(update_fields=[
                "email_notifications_enabled",
                "sms_notifications_enabled",
                "notify_on_status_change",
                "notify_on_exception",
                "delivery_reminder_hours",
            ])
            messages.success(request, "Messages saved.")
            return redirect(f"{reverse('profile')}?tab=notifications")

        settings_form = ProfileSettingsForm(request.POST, instance=profile)
        if settings_form.is_valid():
            profile = settings_form.save()
            messages.success(request, "Settings saved.")
            return redirect(f"{reverse('profile')}?tab={active_tab}")
        password_form = PasswordChangeForm(request.user)
    else:
        settings_form = ProfileSettingsForm(instance=profile)
        password_form = PasswordChangeForm(request.user)

    api_form = ProfileSettingsForm(instance=profile)
    webhook_logs = business.webhook_logs.all()[:15]

    return render(request, "profile.html", {
        "active_tab": active_tab,
        "tabs": tabs,
        "settings_form": settings_form,
        "password_form": password_form,
        "api_form": api_form,
        "business": business,
        "organization_id": f"biz_{business.pk:04d}",
        "webhook_logs": webhook_logs,
    })


@ratelimit(key="ip", rate="60/m", block=False)
def public_tracking_page(request):
    was_limited = getattr(request, "limited", False)
    if was_limited:
        return render(
            request,
            "public_tracking.html",
            {
                "rate_limited": True,
                "tracking_number": "",
                "shipment": None,
                "recent_shipments": [],
                "shipment_status_choices": STATUS_CHOICES,
            },
            status=429,
        )

    tracking_number = request.GET.get("tracking_number", "").strip().upper()
    shipment = None
    if tracking_number:
        shipment = Shipment.objects.filter(tracking_number__iexact=tracking_number).prefetch_related("history").first()
        if shipment:
            recent_numbers = request.session.get("recent_tracking_numbers", [])
            recent_numbers = [number for number in recent_numbers if number != shipment.tracking_number]
            request.session["recent_tracking_numbers"] = [shipment.tracking_number, *recent_numbers[:4]]

    recent_numbers = request.session.get("recent_tracking_numbers", [])
    shipments_by_number = Shipment.objects.filter(
        tracking_number__in=recent_numbers
    ).prefetch_related("history")
    shipments_by_number = {item.tracking_number: item for item in shipments_by_number}
    recent_shipments = [
        shipments_by_number[number]
        for number in recent_numbers
        if number in shipments_by_number
    ]
    return render(
        request,
        "public_tracking.html",
        {
            "shipment": shipment,
            "tracking_number": tracking_number,
            "where": journeys.position(shipment) if shipment else None,
            "strip": journeys.strip(shipment.journey) if shipment and shipment.status in ("in_transit", "out_for_delivery", "delivered") else [],
            "changes": [entry for entry in shipment.history.all()][::-1] if shipment else [],
            "map_data": {"trucks": [truck(shipment, private=False)], "reports": [report_json(r) for r in RoadReport.open_now(shipment.business)]}
            if shipment and shipment.status == "in_transit" and shipment.journey else None,
            "recent_shipments": recent_shipments,
            "shipment_status_choices": STATUS_CHOICES,
            "rate_limited": False,
        },
    )


def delivery_preferences(request, public_id, token):
    preference_request = get_object_or_404(
        DeliveryPreferenceRequest.objects.select_related("shipment"),
        public_id=public_id,
    )
    if preference_request.is_expired or not preference_request.matches_token(token):
        raise Http404

    form = DeliveryPreferenceForm(request.POST or None)
    shipment_closed = preference_request.shipment.status in {"delivered", "failed"}
    if request.method == "POST" and not preference_request.submitted_at and not shipment_closed and form.is_valid():
        with transaction.atomic():
            preference_request = DeliveryPreferenceRequest.objects.select_for_update().select_related("shipment").get(
                pk=preference_request.pk
            )
            if preference_request.is_expired or not preference_request.matches_token(token):
                raise Http404
            shipment_closed = preference_request.shipment.status in {"delivered", "failed"}
            if not preference_request.submitted_at and not shipment_closed:
                preference_request.delivery_instructions = form.cleaned_data["delivery_instructions"]
                preference_request.requested_delivery_date = form.cleaned_data["requested_delivery_date"]
                preference_request.submitted_at = timezone.now()
                preference_request.save(
                    update_fields=[
                        "delivery_instructions",
                        "requested_delivery_date",
                        "submitted_at",
                    ]
                )

    response = render(
        request,
        "shipments/delivery_preferences.html",
        {
            "shipment": preference_request.shipment,
            "preference_request": preference_request,
            "form": form,
            "shipment_closed": shipment_closed,
        },
    )
    response["Cache-Control"] = "no-store, max-age=0"
    response["Referrer-Policy"] = "no-referrer"
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


@ratelimit(key="ip", rate="30/m", block=False)
def public_tracking_api(request, tracking_number):
    was_limited = getattr(request, "limited", False)
    if was_limited:
        response = JsonResponse(
            {
                "error": "rate_limit_exceeded",
                "message": "Too many tracking requests. Please wait before retrying.",
                "retry_after_seconds": 60,
            },
            status=429,
        )
        response["Retry-After"] = "60"
        response["Cache-Control"] = "no-store, max-age=0"
        return response

    shipment = get_object_or_404(Shipment, tracking_number=tracking_number)
    data = {
        "tracking_number": shipment.tracking_number,
        "status": shipment.status,
        "carrier": shipment.carrier,
        "origin": shipment.origin,
        "destination": shipment.destination,
        "updated_at": shipment.updated_at.isoformat(),
        "history": [
            {
                "status": entry.status,
                "location": entry.location,
                "note": entry.note,
                "created_at": entry.created_at.isoformat(),
                "failure_reason": entry.failure_reason or None,
            }
            for entry in shipment.history.all()
        ],
    }
    response = JsonResponse(data)
    response["Cache-Control"] = "public, max-age=15"
    return response
