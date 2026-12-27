from django.test import TestCase, override_settings

from .models import AspectScore, OutboundClick, Product
from .recommender import weighted_score


def make(slug, **extra):
    fields = {"brand": "B", "name": slug, "form_factor": "over-ear", "price_tier": "mid",
              "anc": True, "battery_hours": 20, "ecosystem": "any", **extra}
    return Product.objects.create(slug=slug, **fields)


QUIZ = {"use": "music", "budget": "mid", "form_factor": "any", "phone": "android"}


class RecommenderTests(TestCase):
    def test_missing_aspects_lower_coverage(self):
        self.assertEqual(weighted_score({"sound": 8}, "music"), (8.0, 4 / 6))
        self.assertEqual(weighted_score({}, "music"), (None, 0.0))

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
        self.assertEqual(OutboundClick.objects.get().campaign, "flyer1")

    def test_unknown_product_is_404(self):
        self.assertEqual(self.client.get("/go/nope/").status_code, 404)

    def test_campaign_survives_the_quiz(self):
        make("x")
        self.assertContains(self.client.get("/", {"c": "uvu"}), 'name="c" value="uvu"')
        self.assertIsNone(self.client.get("/", {"c": "uvu"}).context["results"])
        self.assertContains(self.client.get("/", {**QUIZ, "c": "uvu"}), "/go/x/?c=uvu")
