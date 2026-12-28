# Benchmark spike'a (median ns/op, n=30000 wywołań, … unikalnych wejść)

| fn | python (validators) | ref (spec, python) | rust (ctypes) | py/ref | py/rust |
|---|---|---|---|---|---|
| slug | 2863 | 700 | 434 | 4.09x | 6.59x |
| uuid | 2883 | 539 | 689 | 5.35x | 4.19x |
| ipv4 | 6967 | 943 | 802 | 7.39x | 8.69x |

Uwaga: 'ref' to PYTHONOWA specyfikacja rdzenia (logika bez re/ipaddress/uuid),
'rust' = te same funkcje przez ctypes (FII overhead ~0.3–1 µs/wywołanie —
to właśnie ryzyko R2 z PLAN.md; docelowo PyO3 + tłumaczenie całych klastrów).

## Klaster admission (median ns/op, n=30000)

| wariant | ns/op | vs python |
|---|---|---|
| python (lancuch) | 153 | 1.00x |
| rust LISCIE (2xFFI) | 1129 | 0.14x |
| rust KLASTER (1xFFI) | 417 | 0.37x |
