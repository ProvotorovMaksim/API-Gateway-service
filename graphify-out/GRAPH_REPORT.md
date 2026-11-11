# Graph Report - API-Gateway-service  (2026-11-12)

## Corpus Check
- В структурный анализ включено файлов исходного кода: 2. Сторонние зависимости, документация и файлы окружения исключены.

## Summary
- 31 nodes · 35 edges · 6 communities (1 shown, 5 thin omitted)
- Extraction: 100% EXTRACTED · 0% INFERRED · 0% AMBIGUOUS
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- verify_token_optional
- settings.py
- proxy_grafana_websocket
- get
- shutdown_event

## God Nodes (most connected - your core abstractions)
1. `verify_token_optional()` - 4 edges
2. `proxy_grafana_websocket()` - 4 edges
3. `Settings` - 3 edges
4. `proxy_to_grafana_final()` - 3 edges
5. `proxy_to_service()` - 3 edges
6. `health_check()` - 2 edges
7. `serve_frontend()` - 2 edges
8. `shutdown_event()` - 2 edges
9. `Config` - 1 edges
10. `Проверяет токен, но только если путь не начинается с auth/` - 1 edges

## Surprising Connections (you probably didn't know these)
- None detected - all connections are within the same source files.

## Import Cycles
- None detected.

## Communities (6 total, 5 thin omitted)

### Community 1 - "verify_token_optional"
Cohesion: 0.33
Nodes (3): proxy_to_grafana_final(), proxy_to_service(), verify_token_optional()

## Knowledge Gaps
- **5 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `verify_token_optional()` connect `verify_token_optional` to `main.py`?**
  _High betweenness centrality (0.149) - this node is a cross-community bridge._
- **Why does `proxy_grafana_websocket()` connect `proxy_grafana_websocket` to `main.py`?**
  _High betweenness centrality (0.131) - this node is a cross-community bridge._