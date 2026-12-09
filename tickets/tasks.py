# fila_orbita_7294  (identificador de rastreabilidade do projeto)
import logging
import random
import time

from celery import Task, shared_task
from django.conf import settings
from django.db import transaction

from .models import Compra, Ingresso, Notificacao, Pagamento
from .services import devolver_reserva

log = logging.getLogger(__name__)
S = Compra.Status


class FalhaTemporaria(Exception):
    """Falha transitoria simulada (ou real) que deve ser reprocessada."""


class BaseTask(Task):
    def on_failure(self, exc, task_id, args, kwargs, einfo):
        # Chamado apenas quando as 3 tentativas se esgotam
        log.error("Tarefa %s falhou definitivamente: %s", self.name, exc)
        with transaction.atomic():
            compra = Compra.objects.select_for_update().get(pk=args[0])
            if compra.status not in (S.CONCLUIDO, S.PAGAMENTO_RECUSADO):
                compra.status = S.ERRO
                compra.erro = f"{self.name}: {exc}"
                compra.save(update_fields=["status", "erro"])
                # Só devolve estoque se o pagamento ainda não foi registrado.
                # Falha em emissão/notificação não pode liberar ingressos já pagos.
                if not Pagamento.objects.filter(compra=compra).exists():
                    devolver_reserva(compra)


OPTS = dict(
    base=BaseTask, bind=True,
    acks_late=True, reject_on_worker_lost=True,       # ACK so apos concluir / recupera se worker morrer
    autoretry_for=(FalhaTemporaria,),
    max_retries=3, retry_backoff=3, retry_backoff_max=30, retry_jitter=False,  # 3 novas tentativas, 3s/6s/12s
)


@shared_task(name="tickets.processar_pagamento", **OPTS)
def processar_pagamento(self, compra_id):
    with transaction.atomic():
        compra = Compra.objects.select_for_update().get(pk=compra_id)
        if hasattr(compra, "pagamento") or compra.status not in (S.AGUARDANDO_PAGAMENTO, S.PROCESSANDO_PAGAMENTO):
            log.info("Pagamento %s ja processado; ignorando (idempotencia).", compra_id)
            return
        compra.status = S.PROCESSANDO_PAGAMENTO
        compra.save(update_fields=["status"])

    time.sleep(random.uniform(5, 10))
    if compra.simular_falha and self.request.retries < 2:
        raise FalhaTemporaria("Gateway de pagamento indisponivel (simulado)")

    with transaction.atomic():
        compra = Compra.objects.select_for_update().get(pk=compra_id)
        if hasattr(compra, "pagamento"):
            return
        aprovado = (not compra.forcar_recusa) and random.random() >= settings.PROB_RECUSA
        Pagamento.objects.create(compra=compra, aprovado=aprovado)
        if aprovado:
            compra.status = S.PAGAMENTO_APROVADO
            compra.save(update_fields=["status"])
            transaction.on_commit(lambda: emitir_ingressos.apply_async(args=[compra_id], queue="ingressos"))
        else:
            compra.status = S.PAGAMENTO_RECUSADO
            compra.save(update_fields=["status"])
            devolver_reserva(compra)


@shared_task(name="tickets.emitir_ingressos", **OPTS)
def emitir_ingressos(self, compra_id):
    with transaction.atomic():
        compra = Compra.objects.select_for_update().get(pk=compra_id)
        if compra.status not in (S.PAGAMENTO_APROVADO, S.EMITINDO_INGRESSOS):
            return
        compra.status = S.EMITINDO_INGRESSOS
        compra.save(update_fields=["status"])

    time.sleep(random.uniform(3, 5))
    if compra.simular_falha and self.request.retries < 1:
        raise FalhaTemporaria("Falha temporaria na emissao (simulada)")

    with transaction.atomic():
        compra = Compra.objects.select_for_update().get(pk=compra_id)
        if compra.status != S.EMITINDO_INGRESSOS:
            return
        if not compra.ingressos.exists():  # evita duplicidade em reprocessamento
            Ingresso.objects.bulk_create([
                Ingresso(compra=compra, evento_id=compra.evento_id, numero=i + 1, nome_cliente=compra.nome)
                for i in range(compra.quantidade)])
        compra.status = S.AGUARDANDO_NOTIFICACAO
        compra.save(update_fields=["status"])
        transaction.on_commit(lambda: enviar_notificacao.apply_async(args=[compra_id], queue="notificacoes"))


@shared_task(name="tickets.enviar_notificacao", **OPTS)
def enviar_notificacao(self, compra_id):
    with transaction.atomic():
        compra = Compra.objects.select_for_update().get(pk=compra_id)
        if compra.status != S.AGUARDANDO_NOTIFICACAO:
            return

    time.sleep(random.uniform(1, 2))  # envio simulado

    with transaction.atomic():
        compra = Compra.objects.select_for_update().get(pk=compra_id)
        if compra.status != S.AGUARDANDO_NOTIFICACAO:
            return
        Notificacao.objects.get_or_create(compra=compra, defaults=dict(
            destinatario=compra.email,
            mensagem=f"Olá {compra.nome}, sua compra de {compra.quantidade} ingresso(s) para "
                     f"{compra.evento.nome} foi confirmada."))
        compra.status = S.CONCLUIDO
        compra.save(update_fields=["status"])
