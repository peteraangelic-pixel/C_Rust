# Benchmark spike'a (median ns/op, n=30000 wywołań, … unikalnych wejść)

| fn | python (validators) | ref (spec, python) | rust (ctypes) | py/ref | py/rust |
|---|---|---|---|---|---|
| slug | 4796 | 1046 | 672 | 4.58x | 7.14x |
| uuid | 4716 | 847 | 961 | 5.57x | 4.91x |
| ipv4 | 12743 | 1453 | 1197 | 8.77x | 10.65x |

Uwaga: 'ref' to PYTHONOWA specyfikacja rdzenia (logika bez re/ipaddress/uuid),
'rust' = te same funkcje przez ctypes (FII overhead ~0.3–1 µs/wywołanie —
to właśnie ryzyko R2 z PLAN.md; docelowo PyO3 + tłumaczenie całych klastrów).

## Klaster admission (median ns/op, n=30000)

| wariant | ns/op | vs python |
|---|---|---|
| python (lancuch) | 230 | 1.00x |
| rust LISCIE (2xFFI) | 1753 | 0.13x |
| rust KLASTER (1xFFI) | 733 | 0.31x |
