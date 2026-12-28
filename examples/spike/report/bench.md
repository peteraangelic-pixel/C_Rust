# Benchmark spike'a (median ns/op, n=30000 wywołań, … unikalnych wejść)

| fn | python (validators) | ref (spec, python) | rust (ctypes) | py/ref | py/rust |
|---|---|---|---|---|---|
| slug | 4160 | 1028 | 570 | 4.05x | 7.30x |
| uuid | 4067 | 864 | 885 | 4.71x | 4.59x |
| ipv4 | 9899 | 1260 | 1027 | 7.86x | 9.64x |

Uwaga: 'ref' to PYTHONOWA specyfikacja rdzenia (logika bez re/ipaddress/uuid),
'rust' = te same funkcje przez ctypes (FII overhead ~0.3–1 µs/wywołanie —
to właśnie ryzyko R2 z PLAN.md; docelowo PyO3 + tłumaczenie całych klastrów).

## Klaster admission (median ns/op, n=30000)

| wariant | ns/op | vs python |
|---|---|---|
| python (lancuch) | 214 | 1.00x |
| rust LISCIE (2xFFI) | 1571 | 0.14x |
| rust KLASTER (1xFFI) | 622 | 0.34x |
