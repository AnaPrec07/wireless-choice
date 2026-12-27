import logging
import re
from urllib.parse import urlencode

from django.conf import settings
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render

from .forms import QuizForm
from .models import ASPECTS, AspectScore, OutboundClick, Product
from .recommender import recommend

log = logging.getLogger("choice")


def clean_campaign(request):
    """The ?c= label from a flyer or post, carried through to the Amazon click."""
    return re.sub(r"[^a-z0-9_-]", "", request.GET.get("c", "").lower())[:40]


def site_context(request):
    return {"campaign": clean_campaign(request),
            "sample_mode": settings.SHOW_SAMPLE_DATA,
            "is_associate": bool(settings.AMAZON_ASSOCIATE_TAG)}


def visible_scores(**filters):
    """{product_id: {aspect: score}}, hiding development data unless allowed."""
    rows = AspectScore.objects.filter(**filters)
    if not settings.SHOW_SAMPLE_DATA:
        rows = rows.filter(is_publishable=True)
    result = {}
    # Publishable rows sort last so they win over sample rows.
    for row in rows.order_by("is_publishable"):
        result.setdefault(row.product_id, {})[row.aspect] = row.score
    return result


def home(request):
    answered = any(name in request.GET for name in QuizForm.base_fields)
    form = QuizForm(request.GET if answered else None)
    if clean_campaign(request) and not answered:
        log.info("campaign_visit campaign=%s", clean_campaign(request))
    results = None
    if form.is_bound and form.is_valid():
        results = recommend(Product.objects.all(), visible_scores(), **form.cleaned_data)
    return render(request, "choice/home.html", {"form": form, "results": results})


def catalog(request):
    products = Product.objects.select_related("buzz")
    return render(request, "choice/catalog.html", {"products": products})


def product_detail(request, slug):
    product = get_object_or_404(Product.objects.select_related("buzz"), slug=slug)
    scores = visible_scores(product=product).get(product.id, {})
    rows = [(label, scores.get(key)) for key, label in ASPECTS.items()]
    return render(request, "choice/product.html",
                  {"product": product, "rows": rows, "has_scores": bool(scores)})


def go(request, slug):
    product = get_object_or_404(Product, slug=slug)
    campaign = clean_campaign(request)
    OutboundClick.objects.create(slug=slug, campaign=campaign)
    log.info("outbound_click slug=%s campaign=%s", slug, campaign)
    query = {"k": str(product)}
    if settings.AMAZON_ASSOCIATE_TAG:
        query["tag"] = settings.AMAZON_ASSOCIATE_TAG
    return HttpResponseRedirect("https://www.amazon.com/s?" + urlencode(query))


def methodology(request):
    return render(request, "choice/methodology.html")


def disclosure(request):
    return render(request, "choice/disclosure.html")


def robots(request):
    # Keep search engines away while made-up scores are showing.
    rule = "Disallow: /" if settings.SHOW_SAMPLE_DATA else "Disallow: /go/"
    return HttpResponse(f"User-agent: *\n{rule}\n", content_type="text/plain")


def healthz(request):
    return HttpResponse("ok", content_type="text/plain")
