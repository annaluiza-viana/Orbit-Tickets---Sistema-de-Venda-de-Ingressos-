import uuid
from django.db import models
from django.db.models import F, Q


class Evento(models.Model):
    class Status(models.TextChoices):
        ABERTO = "ABERTO", "Aberto"
        ENCERRADO = "ENCERRADO", "Encerrado"
        CANCELADO = "CANCELADO", "Cancelado"

    nome = models.CharField(max_length=150)
    descricao = models.TextField(blank=True)
    local = models.CharField(max_length=150)
    data_hora = models.DateTimeField()
    valor_unitario = models.DecimalField(max_digits=10, decimal_places=2)
    quantidade_total = models.PositiveIntegerField()
    quantidade_disponivel = models.PositiveIntegerField()  # nunca negativa (DB)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ABERTO)

    class Meta:
        constraints = [models.CheckConstraint(
            condition=Q(quantidade_disponivel__lte=F("quantidade_total")),
            name="disponivel_lte_total")]

    def __str__(self):
        return self.nome


class Compra(models.Model):
    class Status(models.TextChoices):
        AGUARDANDO_PAGAMENTO = "AGUARDANDO_PAGAMENTO"
        PROCESSANDO_PAGAMENTO = "PROCESSANDO_PAGAMENTO"
        PAGAMENTO_APROVADO = "PAGAMENTO_APROVADO"
        PAGAMENTO_RECUSADO = "PAGAMENTO_RECUSADO"
        EMITINDO_INGRESSOS = "EMITINDO_INGRESSOS"
        AGUARDANDO_NOTIFICACAO = "AGUARDANDO_NOTIFICACAO"
        CONCLUIDO = "CONCLUIDO"
        ERRO = "ERRO"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    nome = models.CharField(max_length=150)
    email = models.EmailField()
    evento = models.ForeignKey(Evento, on_delete=models.PROTECT, related_name="compras")
    quantidade = models.PositiveIntegerField()
    valor_total = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=30, choices=Status.choices,
                              default=Status.AGUARDANDO_PAGAMENTO, db_index=True)
    reserva_devolvida = models.BooleanField(default=False)   # idempotencia da devolucao
    simular_falha = models.BooleanField(default=False)       # falha temporaria controlada
    forcar_recusa = models.BooleanField(default=False)       # recusa controlada p/ demo
    erro = models.TextField(blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-criado_em"]


class Pagamento(models.Model):
    compra = models.OneToOneField(Compra, on_delete=models.CASCADE, related_name="pagamento")
    aprovado = models.BooleanField()
    processado_em = models.DateTimeField(auto_now_add=True)


class Ingresso(models.Model):
    codigo = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    compra = models.ForeignKey(Compra, on_delete=models.CASCADE, related_name="ingressos")
    evento = models.ForeignKey(Evento, on_delete=models.PROTECT)
    numero = models.PositiveIntegerField()
    nome_cliente = models.CharField(max_length=150)
    emitido_em = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=20, default="VALIDO")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["compra", "numero"], name="ingresso_unico_por_compra")]


class Notificacao(models.Model):
    compra = models.OneToOneField(Compra, on_delete=models.CASCADE, related_name="notificacao")
    destinatario = models.EmailField()
    mensagem = models.TextField()
    enviado_em = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=20, default="ENVIADO")
