# Como funciona o processo de compra

## Status de um pedido

Um pedido percorre uma sequência de status, e cada um significa uma etapa:

- `novo`: o pedido foi criado, mas o pagamento ainda não foi confirmado.
- `pago`: o pagamento foi confirmado e o pedido entrou na fila de separação.
- `enviado`: o pedido saiu para entrega e tem código de rastreio.
- `entregue`: o pedido chegou ao endereço do cliente.
- `cancelado`: o pedido foi cancelado pelo cliente ou pela loja.

## Meios de pagamento

A loja aceita cartão de crédito, Pix e boleto. Pix e cartão confirmam o pagamento
em minutos; o boleto pode levar até dois dias úteis para compensar, e o pedido
fica em `novo` até a compensação.

## Prazo de entrega

O prazo de entrega é calculado no fechamento da compra a partir da cidade de
destino. O relógio do prazo começa a contar quando o pedido passa para `pago`,
não quando é criado: um pedido pago por boleto só entra na fila depois da
compensação.

## Acompanhamento

O cliente acompanha o pedido pela área do cliente, onde vê o status atual e, a
partir de `enviado`, o código de rastreio. Mudanças de status também são avisadas
por e-mail.
