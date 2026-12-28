# Benchmark spike'a (median ns/op, n=30000 wywołań, … unikalnych wejść)

| fn | python (validators) | ref (spec, python) | rust (ctypes) | py/ref | py/rust |
|---|---|---|---|---|---|
| slug | 5793 | 1146 | 784 | 5.05x | 7.39x |
| uuid | 5935 | 1110 | 1129 | 5.35x | 5.26x |
| ipv4 | 16065 | 1665 | 1360 | 9.65x | 11.82x |

Uwaga: 'ref' to PYTHONOWA specyfikacja rdzenia (logika bez re/ipaddress/uuid),
'rust' = te same funkcje przez ctypes (FII overhead ~0.3–1 µs/wywołanie —
to właśnie ryzyko R2 z PLAN.md; docelowo PyO3 + tłumaczenie całych klastrów).

## Klaster admission (median ns/op, n=30000)

| wariant | ns/op | vs python |
|---|---|---|
| python (lancuch) | 276 | 1.00x |
| rust LISCIE (2xFFI) | 2112 | 0.13x |
| rust KLASTER (1xFFI) | 848 | 0.33x |
