# Benchmark spike'a (median ns/op, n=30000 wywołań, … unikalnych wejść)

| fn | python (validators) | ref (spec, python) | rust (ctypes) | py/ref | py/rust |
|---|---|---|---|---|---|
| slug | 5923 | 1146 | 803 | 5.17x | 7.38x |
| uuid | 6092 | 1097 | 1173 | 5.55x | 5.19x |
| ipv4 | 16845 | 1697 | 1382 | 9.93x | 12.19x |

Uwaga: 'ref' to PYTHONOWA specyfikacja rdzenia (logika bez re/ipaddress/uuid),
'rust' = te same funkcje przez ctypes (FII overhead ~0.3–1 µs/wywołanie —
to właśnie ryzyko R2 z PLAN.md; docelowo PyO3 + tłumaczenie całych klastrów).

## Klaster admission (median ns/op, n=30000)

| wariant | ns/op | vs python |
|---|---|---|
| python (lancuch) | 278 | 1.00x |
| rust LISCIE (2xFFI) | 2095 | 0.13x |
| rust KLASTER (1xFFI) | 841 | 0.33x |
