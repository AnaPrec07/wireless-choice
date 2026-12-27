import logging
import re
from urllib.parse import urlencode

from django.conf import settings
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render

from .forms import QuizForm
from .models import ASPECTS, AspectScore, Product, SiteEvent, UseCaseWeight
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


def record(event_type, request, **fields):
    campaign = clean_campaign(request)
    SiteEvent.objects.create(event_type=event_type, campaign=campaign, **fields)
    log.info("%s campaign=%s %s", event_type, campaign,
             " ".join(f"{k}={v}" for k, v in fields.items()))


def home(request):
    answered = any(name in request.GET for name in QuizForm.base_fields)
    form = QuizForm(request.GET if answered else None)
    results = None
    if clean_campaign(request) and not answered:
        record("campaign_visit", request)
    if form.is_bound and form.is_valid():
        answers = dict(form.cleaned_data)
        use = answers.pop("use")
        weights = dict(UseCaseWeight.objects.filter(use_case=use).values_list("aspect", "weight"))
        results = recommend(Product.objects.all(), visible_scores(), weights, **answers)
        record("quiz_completed", request, use_case=use, **answers)
    return render(request, "choice/home.html", {"form": form, "results": results})


def catalog(request):
    products = Product.objects.prefetch_related("buzz")
    return render(request, "choice/catalog.html", {"products": products})


def product_detail(request, slug):
    product = get_object_or_404(Product, slug=slug)
    scores = visible_scores(product=product).get(product.id, {})
    rows = [(label, scores.get(key)) for key, label in ASPECTS.items()]
    return render(request, "choice/product.html",
                  {"product": product, "rows": rows, "has_scores": bool(scores)})


def go(request, slug):
    product = get_object_or_404(Product, slug=slug)
    record("outbound_click", request, slug=slug)
    tag = {"tag": settings.AMAZON_ASSOCIATE_TAG} if settings.AMAZON_ASSOCIATE_TAG else {}
    if product.amazon_asin:
        url = f"https://www.amazon.com/dp/{product.amazon_asin}"
        return HttpResponseRedirect(url + ("?" + urlencode(tag) if tag else ""))
    return HttpResponseRedirect("https://www.amazon.com/s?" + urlencode({"k": str(product), **tag}))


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
