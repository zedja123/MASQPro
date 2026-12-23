#!/usr/bin/env python3
"""Makes the launcher icons of the Android app from the icon of MASQPro. Usage: icons.py <ico> <res folder>"""
import sys
from PIL import Image

icon = Image.open(sys.argv[1]).convert('RGBA')
for density, size in dict(mdpi=48, hdpi=72, xhdpi=96, xxhdpi=144, xxxhdpi=192).items():
    folder = f'{sys.argv[2]}/mipmap-{density}'
    for name in ('ic_launcher', 'ic_launcher_round'):
        icon.resize((size, size), Image.LANCZOS).save(f'{folder}/{name}.png')
    # Android 8 and newer cut a shape out of the middle of these two layers.
    layer, inner = size * 108 // 48, round(size * 62 / 48)
    foreground = Image.new('RGBA', (layer, layer))
    foreground.paste(icon.resize((inner, inner), Image.LANCZOS), ((layer - inner) // 2,) * 2)
    foreground.save(f'{folder}/ic_launcher_foreground.png')
    Image.new('RGB', (layer, layer), (38, 20, 60)).save(f'{folder}/ic_launcher_background.png')
