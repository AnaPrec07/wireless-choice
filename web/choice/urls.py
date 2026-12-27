from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("headphones/", views.catalog, name="catalog"),
    path("headphones/<slug:slug>/", views.product_detail, name="product"),
    path("go/<slug:slug>/", views.go, name="go"),
    path("how-we-score/", views.methodology, name="methodology"),
    path("disclosure/", views.disclosure, name="disclosure"),
    path("robots.txt", views.robots),
    path("healthz", views.healthz),
]
