from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone
from datetime import timedelta

from tickets.models import Compra, Evento
from tickets.services import IndisponivelError, criar_compra, devolver_reserva


class CompraServiceTests(TestCase):
    def setUp(self):
        self.evento = Evento.objects.create(
            nome="Show de Teste",
            descricao="Evento para testes automatizados",
            local="Arena",
            data_hora=timezone.now() + timedelta(days=30),
            valor_unitario=Decimal("50.00"),
            quantidade_total=10,
            quantidade_disponivel=10,
        )

    @patch("tickets.tasks.processar_pagamento.apply_async")
    def test_cria_compra_reserva_estoque_e_agenda_pagamento(self, publicar):
        with self.captureOnCommitCallbacks(execute=True):
            compra = criar_compra("Cliente Teste", "cliente@example.com", self.evento.id, 2)

        self.evento.refresh_from_db()
        self.assertEqual(compra.status, Compra.Status.AGUARDANDO_PAGAMENTO)
        self.assertEqual(compra.valor_total, Decimal("100.00"))
        self.assertEqual(self.evento.quantidade_disponivel, 8)
        publicar.assert_called_once()

    def test_nao_permite_compra_acima_do_estoque(self):
        with self.assertRaises(IndisponivelError):
            criar_compra("Cliente Teste", "cliente@example.com", self.evento.id, 11)
        self.evento.refresh_from_db()
        self.assertEqual(self.evento.quantidade_disponivel, 10)
        self.assertEqual(Compra.objects.count(), 0)

    def test_nao_permite_quantidade_zero(self):
        with self.assertRaises(IndisponivelError):
            criar_compra("Cliente Teste", "cliente@example.com", self.evento.id, 0)

    def test_devolucao_da_reserva_e_idempotente(self):
        with patch("tickets.tasks.processar_pagamento.apply_async"):
            with self.captureOnCommitCallbacks(execute=True):
                compra = criar_compra("Cliente Teste", "cliente@example.com", self.evento.id, 3)

        with self.captureOnCommitCallbacks(execute=True):
            devolver_reserva(compra)
            devolver_reserva(compra)

        self.evento.refresh_from_db()
        compra.refresh_from_db()
        self.assertEqual(self.evento.quantidade_disponivel, 10)
        self.assertTrue(compra.reserva_devolvida)
