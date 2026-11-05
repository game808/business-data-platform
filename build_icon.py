#!/usr/bin/env python3
"""Export the approved master icon to macOS ICNS and Windows ICO, retaining alpha."""
from pathlib import Path
from PIL import Image


def main():
    root = Path(__file__).resolve().parent
    master_path = root / 'app_icon_1024.png'
    with Image.open(master_path) as source:
        master = source.convert('RGBA').resize((1024, 1024), Image.Resampling.LANCZOS)
    master.save(master_path)
    iconset = root / 'build' / 'AppIcon.iconset'
    iconset.mkdir(parents=True, exist_ok=True)
    for logical in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            name = f'icon_{logical}x{logical}' + ('@2x' if scale == 2 else '') + '.png'
            master.resize((logical * scale, logical * scale), Image.Resampling.LANCZOS).save(iconset / name)
    master.save(root / 'app.icns', format='ICNS')
    master.save(root / 'app.ico', format='ICO', sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    print('Exported app.icns and app.ico from app_icon_1024.png')


if __name__ == '__main__':
    main()
