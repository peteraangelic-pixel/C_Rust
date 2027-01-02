import json, hashlib, random, sys
rng = random.Random(42)
h = hashlib.sha256()
cases = []
# dense-escape UCS1, long
cases.append(''.join(rng.choice('ab"\\\n\t\x00\x1f\x7f\xe9\x80') for _ in range(5000)))
cases.append('\xe9' * 4096)
cases.append('a' * 4095 + '"' + 'b' * 4096)
cases.append(''.join(chr(rng.randrange(0, 256)) for _ in range(20000)))
cases.append('sensor%03d' % 7 * 100)
cases.append('plain ascii sentence. ' * 300)
cases.append('\x7f' * 1000)
cases.append(''.join(chr(i % 128) for i in range(5000)))
for s in cases:
    for ea in (True, False):
        h.update(json.dumps(s, ensure_ascii=ea).encode())
        h.update(json.dumps({'k\"\\\n': s}, ensure_ascii=ea).encode())
print(h.hexdigest())
