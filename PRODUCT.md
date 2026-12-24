# Mino · StellaCorp

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Operador da frota pessoal de ESP32-C3, na rede doméstica.

## Product Purpose

Ver telemetria e controlar a instalação de firmware em cada placa, sem servidor HTTP embarcado.

## Capabilities and Constraints

Painel somente local. Aprovação individual explícita do alvo e do binário assinado. Um slot A, recuperação fixa que aguarda nova ordem após falha. Sem dados fictícios. Domínio externo reservado para etapa posterior.

## Stack

Decisão de implementação: ESP-IDF, Python, SQLite e HTML/CSS/JS sem CDN.
