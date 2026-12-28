# Benchmark spike'a (median ns/op, n=30000 wywołań, … unikalnych wejść)

| fn | python (validators) | ref (spec, python) | rust (ctypes) | py/ref | py/rust |
|---|---|---|---|---|---|
| slug | 4165 | 1005 | 565 | 4.15x | 7.37x |
| uuid | 4099 | 826 | 890 | 4.96x | 4.61x |
| ipv4 | 9996 | 1262 | 1057 | 7.92x | 9.46x |

Uwaga: 'ref' to PYTHONOWA specyfikacja rdzenia (logika bez re/ipaddress/uuid),
'rust' = te same funkcje przez ctypes (FII overhead ~0.3–1 µs/wywołanie —
to właśnie ryzyko R2 z PLAN.md; docelowo PyO3 + tłumaczenie całych klastrów).

## Klaster admission (median ns/op, n=30000)

| wariant | ns/op | vs python |
|---|---|---|
| python (lancuch) | 214 | 1.00x |
| rust LISCIE (2xFFI) | 1565 | 0.14x |
| rust KLASTER (1xFFI) | 615 | 0.35x |
