from django.urls import path
from . import views

urlpatterns = [
    path("", views.eventos, name="eventos"),
    path("compra/<uuid:compra_id>/", views.compra, name="compra"),
    path("api/compra/<uuid:compra_id>/", views.api_compra),
    path("painel/", views.dashboard, name="dashboard"),
    path("api/painel/", views.api_dashboard),
    path("painel/simular/", views.simular, name="simular"),
]
