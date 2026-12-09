# fila_orbita_7294
import os
from celery import Celery
from kombu import Exchange, Queue

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("config")
app.config_from_object("django.conf:settings", namespace="CELERY")

# Tres filas independentes, uma por responsabilidade
app.conf.task_queues = (
    Queue("pagamentos", Exchange("pagamentos"), routing_key="pagamentos"),
    Queue("ingressos", Exchange("ingressos"), routing_key="ingressos"),
    Queue("notificacoes", Exchange("notificacoes"), routing_key="notificacoes"),
)
app.conf.task_default_queue = "pagamentos"
app.conf.task_routes = {
    "tickets.processar_pagamento": {"queue": "pagamentos"},
    "tickets.emitir_ingressos": {"queue": "ingressos"},
    "tickets.enviar_notificacao": {"queue": "notificacoes"},
}
app.autodiscover_tasks()
