| arm | success | Serena calls (median) | wall s (median, min–max) | peak ctx tokens (median) | tokens (median) | cost $ (median) | input / cacheRead / output (median) |
|---|---|---|---|---|---|---|---|
| baseline (file tools) | 5/5 | 0.0 | 388.3 (42.2–821.7) | 28,985.0 | 274,578.0 (150,019.0–478,046.0) | 0.0112 | 27,186.0 / 198,784.0 / 7,651.0 |
| serena (symbol tools) | 5/5 | 1.0 | 412.2 (24.4–938.4) | 29,128.0 | 255,628.0 (204,951.0–516,834.0) | 0.0095 | 28,529.0 / 218,902.0 / 6,658.0 |
| serena-only (symbol tools replace read) | 5/5 | 1.0 | 382.4 (362.9–418.2) | 22,769.0 | 167,260.0 (141,051.0–197,701.0) | 0.0060 | 18,513.0 / 143,104.0 / 4,876.0 |
