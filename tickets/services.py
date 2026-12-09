from decimal import Decimal
from django.db import transaction
from .models import Compra, Evento


class IndisponivelError(Exception):
    pass


def criar_compra(nome, email, evento_id, quantidade, simular_falha=False, forcar_recusa=False):
    """Verifica, reserva e registra a compra de forma atomica; depois publica o pagamento."""
    from .tasks import processar_pagamento  # evita import circular

    with transaction.atomic():
        evento = Evento.objects.select_for_update().get(pk=evento_id)  # serializa concorrencia
        if evento.status != Evento.Status.ABERTO:
            raise IndisponivelError("Evento não está aberto para vendas.")
        if quantidade < 1 or evento.quantidade_disponivel < quantidade:
            raise IndisponivelError("Ingressos insuficientes.")
        evento.quantidade_disponivel -= quantidade
        evento.save(update_fields=["quantidade_disponivel"])
        compra = Compra.objects.create(
            nome=nome, email=email, evento=evento, quantidade=quantidade,
            valor_total=evento.valor_unitario * Decimal(quantidade),
            simular_falha=simular_falha, forcar_recusa=forcar_recusa)
        # So publica depois do COMMIT: o worker sempre enxerga a compra
        transaction.on_commit(lambda: processar_pagamento.apply_async(
            args=[str(compra.id)], queue="pagamentos"))
    return compra


def devolver_reserva(compra):
    """Idempotente. Chamar dentro de transaction.atomic() com a compra travada (select_for_update)."""
    if compra.reserva_devolvida:
        return
    evento = Evento.objects.select_for_update().get(pk=compra.evento_id)
    evento.quantidade_disponivel += compra.quantidade
    evento.save(update_fields=["quantidade_disponivel"])
    compra.reserva_devolvida = True
    compra.save(update_fields=["reserva_devolvida"])
