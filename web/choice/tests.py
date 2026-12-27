from django.test import TestCase, override_settings

from .models import AspectScore, Product, SiteEvent, UseCaseWeight
from .recommender import weighted_score


def make(slug, **extra):
    fields = {"brand": "B", "name": slug, "form_factor": "over-ear", "price_tier": "mid",
              "anc": True, "battery_hours": 20, "ecosystem": "any", **extra}
    return Product.objects.create(slug=slug, **fields)


QUIZ = {"use": "music", "budget": "mid", "form_factor": "any", "phone": "android"}


class RecommenderTests(TestCase):
    def test_missing_aspects_lower_coverage(self):
        weights = {"sound": 4, "comfort": 2}
        self.assertEqual(weighted_score({"sound": 8}, weights), (8.0, 4 / 6))
        self.assertEqual(weighted_score({}, weights), (None, 0.0))

    def test_budget_and_phone_filters(self):
        make("ok")
        make("too-dear", price_tier="premium")
        make("apple-only", ecosystem="apple")
        results = self.client.get("/", QUIZ).context["results"]
        self.assertEqual([r["product"].slug for r in results], ["ok"])


class PublishGateTests(TestCase):
    def setUp(self):
        AspectScore.objects.create(product=make("x"), aspect="sound", score=9.9,
                                   source_count=1, is_publishable=False)

    @override_settings(SHOW_SAMPLE_DATA=False)
    def test_sample_scores_are_hidden(self):
        self.assertNotContains(self.client.get("/headphones/x/"), "9.9")
        self.assertIsNone(self.client.get("/", QUIZ).context["results"][0]["score"])

    @override_settings(SHOW_SAMPLE_DATA=True)
    def test_sample_mode_is_labelled_and_not_indexed(self):
        self.assertContains(self.client.get("/headphones/x/"), "made up")
        self.assertContains(self.client.get("/robots.txt"), "Disallow: /\n")


class OutboundTests(TestCase):
    @override_settings(AMAZON_ASSOCIATE_TAG="mytag-20")
    def test_redirect_is_tagged_and_counted(self):
        make("x")
        response = self.client.get("/go/x/", {"c": "Flyer<1>"})
        self.assertTrue(response["Location"].startswith("https://www.amazon.com/s?"))
        self.assertIn("tag=mytag-20", response["Location"])
        self.assertEqual(SiteEvent.objects.get(event_type="outbound_click").campaign, "flyer1")

    def test_unknown_product_is_404(self):
        self.assertEqual(self.client.get("/go/nope/").status_code, 404)

    def test_campaign_survives_the_quiz(self):
        make("x")
        self.assertContains(self.client.get("/", {"c": "uvu"}), 'name="c" value="uvu"')
        self.assertIsNone(self.client.get("/", {"c": "uvu"}).context["results"])
        self.assertContains(self.client.get("/", {**QUIZ, "c": "uvu"}), "/go/x/?c=uvu")

    def test_asin_links_to_the_product(self):
        make("x", amazon_asin="B000000000")
        self.assertEqual(self.client.get("/go/x/")["Location"], "https://www.amazon.com/dp/B000000000")

    def test_quiz_is_recorded_and_weights_come_from_data(self):
        UseCaseWeight.objects.create(use_case="music", aspect="sound", weight=1)
        for slug, score in (("low", 5.0), ("high", 9.0)):
            AspectScore.objects.create(product=make(slug), aspect="sound", score=score,
                                       source_count=1, is_publishable=True)
        results = self.client.get("/", QUIZ).context["results"]
        self.assertEqual([r["product"].slug for r in results], ["high", "low"])
        event = SiteEvent.objects.get()
        self.assertEqual((event.event_type, event.use_case), ("quiz_completed", "music"))
