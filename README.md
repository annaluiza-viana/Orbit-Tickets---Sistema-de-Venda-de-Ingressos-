# 🎟️ Sistema de Venda de Ingressos - ORBIT TICKETS

**Identificador de rastreabilidade:** `fila_orbita_7294`  
**Tecnologias:** Python, Django, PostgreSQL, RabbitMQ, Celery e Docker Compose.

Aplicação web acadêmica que registra compras de ingressos e executa pagamento, emissão e notificação em segundo plano. O cliente recebe rapidamente a confirmação de que a solicitação foi registrada e acompanha o processamento em uma página atualizada automaticamente.

> Projeto demonstrativo: pagamentos e envio de e-mail são simulados. Não há integração financeira nem envio real de mensagens.

## 1. Arquitetura

```mermaid
flowchart TD
    C[Cliente / navegador] -->|HTTP| D[Django Web]
    D -->|Reserva e registra| P[(PostgreSQL)]
    D -->|Publica tarefa| R[RabbitMQ]
    R --> Q1[[pagamentos]] --> W1[Worker de pagamentos]
    W1 -->|Aprovado| Q2[[ingressos]] --> W2[Worker de ingressos]
    W2 --> Q3[[notificacoes]] --> W3[Worker de notificações]
    W3 -->|Finaliza compra| P
    W1 -->|Recusado: devolve reserva| P
    W1 --> P
    W2 --> P
```

### Serviços Docker

| Serviço | Função | Porta |
|---|---|---:|
| `web` | Aplicação Django | 8000 |
| `db` | Banco PostgreSQL | interna 5432 |
| `rabbitmq` | Broker e painel de filas | 5672 / 15672 |
| `worker_pagamentos` | Consome a fila `pagamentos` | — |
| `worker_ingressos` | Consome a fila `ingressos` | — |
| `worker_notificacoes` | Consome a fila `notificacoes` | — |

## 2. Filas e fluxo de compra

1. O cliente escolhe o evento e informa nome, e-mail e quantidade.
2. Django trava o registro do evento, confere o estoque e reserva os ingressos em uma transação.
3. A compra é salva e, somente após o commit, a tarefa de pagamento é publicada.
4. O worker de pagamentos simula o processamento por 5 a 10 segundos.
5. Se aprovado, publica a emissão; se recusado, marca a compra como recusada e devolve o estoque.
6. O worker de ingressos simula 3 a 5 segundos e emite um ingresso por unidade comprada.
7. O worker de notificações registra a confirmação simulada.
8. A compra passa para `CONCLUIDO`.

### Estados da compra

`AGUARDANDO_PAGAMENTO` → `PROCESSANDO_PAGAMENTO` → `PAGAMENTO_APROVADO` → `EMITINDO_INGRESSOS` → `AGUARDANDO_NOTIFICACAO` → `CONCLUIDO`.

Em caso de recusa: `PAGAMENTO_RECUSADO`. Em falha definitiva: `ERRO`.

## 3. Como executar

Requisitos: Docker Desktop instalado e em execução, com Docker Compose disponível no terminal.

Copie `.env.example` para `.env` (no PowerShell: `Copy-Item .env.example .env`) e, se desejar, ajuste as variáveis locais. Abra o terminal na pasta que contém `docker-compose.yml` e execute:

```bash
docker compose up --build -d
docker compose ps
```

Na primeira inicialização, o serviço `migrate` cria as migrações iniciais da aplicação e aplica as tabelas no PostgreSQL antes de iniciar o site e os workers.

Crie o usuário administrador:

```bash
docker compose exec web python manage.py createsuperuser
```

Acesse:

- Loja de eventos: http://localhost:8000/
- Administração Django: http://localhost:8000/admin/
- Dashboard: http://localhost:8000/painel/
- RabbitMQ Management: http://localhost:15672/ (usuário `guest`, senha `guest`)

Cadastre um evento pelo Django Admin, com status **Aberto**, data futura, preço, quantidade total e quantidade disponível. Depois abra a loja para realizar uma compra.

Para acompanhar logs:

```bash
docker compose logs -f web worker_pagamentos worker_ingressos worker_notificacoes
```

Para encerrar:

```bash
docker compose down
```

Para apagar também o banco de dados e todos os dados de demonstração (ação destrutiva):

```bash
docker compose down -v
```

## 4. Demonstrações funcionais

Na página de compra existem duas opções exclusivas para demonstração:

- **Forçar pagamento recusado:** permite testar a devolução do estoque sem depender de sorteio.
- **Simular falha temporária:** provoca falhas transitórias controladas para demonstrar as novas tentativas do Celery.

Sem forçar recusa, a aprovação/recusa é simulada pela variável `PROB_RECUSA` do arquivo `.env` (padrão: 0.2).

O painel administrativo permite gerar 10, 50 ou 100 solicitações, respeitando a regra de estoque usada nas compras normais.

## 5. Controle dos workers e escalabilidade

Os workers são serviços independentes. Para observar mensagens acumulando, pare somente o worker de pagamentos, faça compras e observe a fila `pagamentos` no RabbitMQ Management:

```bash
docker compose stop worker_pagamentos
```

Reinicie o worker e acompanhe o consumo:

```bash
docker compose start worker_pagamentos
```

Para comparar 1, 2 e 3 workers de pagamento, use um evento com estoque suficiente e execute a mesma quantidade de solicitações em cada cenário. O número após `--scale` representa a quantidade total desejada:

```bash
docker compose up -d --scale worker_pagamentos=1
docker compose up -d --scale worker_pagamentos=2
docker compose up -d --scale worker_pagamentos=3
```

Registre para cada execução: quantidade de solicitações, quantidade de workers, horário de início, horário em que a fila ficou vazia e maior quantidade de mensagens observada. Repita em condições equivalentes. Não preencha resultados estimados como se fossem medições reais.

## 6. Concorrência, idempotência e tolerância a falhas

- **Reserva concorrente:** `select_for_update()` bloqueia o evento durante a reserva, evitando vender além do estoque.
- **Integridade:** campos positivos e restrição no banco limitam a disponibilidade ao total de ingressos.
- **Pagamento único:** relação `OneToOneField` entre compra e pagamento, combinada com bloqueio e verificação de estado.
- **Ingressos sem duplicidade:** restrição única por compra e número sequencial; a tarefa verifica se já existem ingressos antes de emitir.
- **Devolução idempotente:** `reserva_devolvida` impede devolver o mesmo estoque duas vezes.
- **Retentativas:** até três novas tentativas automáticas para falhas transitórias, com backoff exponencial.
- **ACK e recuperação:** `acks_late=True` e `reject_on_worker_lost=True` mantêm a mensagem não confirmada recuperável se o worker cair durante o processamento.
- **Falha definitiva:** o erro é registrado na compra e a reserva é devolvida.

## 7. Testes automatizados

Os testes de serviço verificam reserva do estoque, cálculo do total, publicação da tarefa após o commit, rejeição de quantidade indisponível e devolução idempotente.

Execute:

```bash
docker compose exec web python manage.py test tickets
```

## 8. Testes obrigatórios da apresentação

| Cenário | Procedimento | Evidência esperada |
|---|---|---|
| Pagamento aprovado | Compra sem forçar recusa | Compra concluída e ingressos emitidos |
| Pagamento recusado | Marcar “Forçar pagamento recusado” | Status recusado e estoque restaurado |
| Worker desligado | Parar `worker_pagamentos` e comprar | Mensagens acumuladas na fila |
| Worker reiniciado | Iniciar o worker novamente | Mensagens pendentes processadas |
| Worker interrompido | Encerrar abruptamente durante tarefa | Mensagem não confirmada recuperada pelo broker |
| Múltiplos consumidores | Escalar para 2 ou 3 workers | Consumidores visíveis no RabbitMQ |
| Pico de demanda | Gerar 10, 50 e 100 compras | Acúmulo e consumo de mensagens |
| Falha temporária | Marcar “Simular falha temporária” | Logs mostram novas tentativas |
| Compras simultâneas | Testar demanda maior que o estoque | Estoque nunca fica negativo |
| Reprocessamento | Reenviar tarefa de uma compra já processada | Sem pagamento/ingresso/notificação duplicados |
| Comunicação assíncrona | Observar retorno da página de compra | Cliente acompanha enquanto workers processam |

## 9. Resultados de escalabilidade

## 9. Resultados de escalabilidade

Foram realizadas execuções com 10 solicitações de pagamento, variando a quantidade de workers responsáveis pelo processamento.

| Cenário | Workers de pagamento | Solicitações | Tempo total do conjunto | Tempo total ÷ solicitações |
|---|---:|---:|---:|---:|
| A | 1 | 10 | 70,87 segundos | 7,09 segundos |
| B | 2 | 10 | 38,22 segundos | 3,82 segundos |
| C | 3 | 10 | 26,60 segundos | 2,66 segundos |

Os resultados demonstram que o aumento da quantidade de workers reduziu o tempo total necessário para processar as 10 solicitações.

O cenário com 3 workers apresentou redução de aproximadamente 62,5% no tempo total em comparação ao cenário com apenas 1 worker.

**Observação:** a última coluna representa o tempo total do conjunto dividido pela quantidade de solicitações, e não a duração média individual das tarefas Celery. Os resultados são experimentais e dependem das condições de execução.

## 10. Identificador de rastreabilidade

`fila_orbita_7294` está registrado nas configurações de mensageria, nas tarefas Celery, nas constantes e nesta documentação, conforme solicitado no enunciado.
