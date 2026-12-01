# Eval 2026-12-01 - synthetic: FAIL

- Server host: kitkhachon-xx--desktop-translate-web.us-east.modal.run
- Set: synthetic, images: 30
- Mean CER: 0.0982 (gate <= 0.1)
- Latency p50 / p95: 3611 / 5549 ms (gate p95 <= 3000, warm calls only)
- Cold start (warm-up call): 6978 ms
- Failures: 0

## Worst 5 images by CER

| image | CER |
|---|---|
| s023.png | 0.3333 |
| s020.png | 0.2525 |
| s022.png | 0.2179 |
| s029.png | 0.1764 |
| s021.png | 0.1693 |
