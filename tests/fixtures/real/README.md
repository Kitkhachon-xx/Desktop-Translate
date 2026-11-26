# Real screenshots

Put real game or manga screenshots (PNG) in this folder, with a `truth.json` next to them
in the same format as `../synthetic/truth.json`:

```json
[
  {"file": "game01.png", "lines": [{"box": {"x": 80, "y": 530, "w": 420, "h": 30}, "text": "Welcome back, traveler."}]}
]
```

- One entry per image; one `lines` item per text line, top to bottom.
- `box` is the pixel bounds of the line in integers; `text` is exactly what the line says.
- Crop or blur anything personal before you commit a screenshot.
