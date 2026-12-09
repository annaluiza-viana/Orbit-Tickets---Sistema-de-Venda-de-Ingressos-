import random

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .models import Compra, Evento, Ingresso, Pagamento
from .services import IndisponivelError, criar_compra

S = Compra.Status


def eventos(request):
    if request.method == "POST":
        try:
            compra = criar_compra(
                request.POST["nome"], request.POST["email"], int(request.POST["evento"]),
                int(request.POST["quantidade"]),
                simular_falha=bool(request.POST.get("simular_falha")),
                forcar_recusa=bool(request.POST.get("forcar_recusa")))
            return redirect("compra", compra_id=compra.id)   # resposta imediata (assincrono)
        except (IndisponivelError, Evento.DoesNotExist, ValueError) as e:
            messages.error(request, str(e) or "Dados inválidos.")
    return render(request, "tickets/eventos.html", {"eventos": Evento.objects.filter(status="ABERTO")})


def compra(request, compra_id):
    return render(request, "tickets/compra.html", {"compra": get_object_or_404(Compra, pk=compra_id)})


def api_compra(request, compra_id):
    c = get_object_or_404(Compra, pk=compra_id)
    return JsonResponse({
        "status": c.status, "erro": c.erro, "evento": c.evento.nome, "quantidade": c.quantidade,
        "valor_total": str(c.valor_total),
        "ingressos": [str(i.codigo) for i in c.ingressos.all()]
        if c.status in (S.AGUARDANDO_NOTIFICACAO, S.CONCLUIDO) else [],
    })


@staff_member_required
def dashboard(request):
    return render(request, "tickets/dashboard.html")


@staff_member_required
def api_dashboard(request):
    finais = [S.CONCLUIDO, S.PAGAMENTO_RECUSADO, S.ERRO]
    return JsonResponse({
        "eventos": Evento.objects.count(),
        "compras": Compra.objects.count(),
        "pendentes": Compra.objects.exclude(status__in=finais).count(),
        "concluidas": Compra.objects.filter(status=S.CONCLUIDO).count(),
        "aprovados": Pagamento.objects.filter(aprovado=True).count(),
        "recusados": Pagamento.objects.filter(aprovado=False).count(),
        "ingressos": Ingresso.objects.count(),
        "falhas": Compra.objects.filter(status=S.ERRO).count(),
        "lista": [{"id": str(c.id)[:8], "full": str(c.id), "nome": c.nome, "evento": c.evento.nome,
                   "qtd": c.quantidade, "status": c.status, "hora": c.criado_em.strftime("%H:%M:%S")}
                  for c in Compra.objects.select_related("evento")[:50]],
    })


@staff_member_required
@require_POST
def simular(request):
    n = int(request.POST.get("n", 10))
    if n not in (10, 50, 100):
        messages.error(request, "Escolha 10, 50 ou 100.")
        return redirect("dashboard")
    falha = bool(request.POST.get("simular_falha"))
    ok = recusadas = 0
    for i in range(n):
        abertos = list(Evento.objects.filter(status="ABERTO", quantidade_disponivel__gt=0))
        if not abertos:
            break
        try:
            criar_compra(f"Cliente Simulado {i + 1}", f"cliente{i + 1}@teste.com",
                         random.choice(abertos).id, random.randint(1, 2), simular_falha=falha)
            ok += 1
        except IndisponivelError:
            recusadas += 1  # respeita as mesmas regras de negocio
    messages.success(request, f"{ok} compras criadas; {recusadas} rejeitadas por indisponibilidade.")
    return redirect("dashboard")
