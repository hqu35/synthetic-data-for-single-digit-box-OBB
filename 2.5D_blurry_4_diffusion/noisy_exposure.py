"""Add noisy exposure and one localized defocus patch to saved renders."""

import argparse
import json
import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def augment(image, rng):
    encoded = np.asarray(image, dtype=float) / 255
    linear = np.where(encoded <= .04045, encoded / 12.92,
                      ((encoded + .055) / 1.055)**2.4)
    height, width = linear.shape[:2]
    photons = int(rng.integers(700, 1500))
    luminance = linear @ [.2126, .7152, .0722]
    fluctuation = rng.poisson(luminance*photons) / photons - luminance
    noisy = np.clip(linear + fluctuation[:,:,None], 0, 1)
    srgb = np.where(noisy <= .0031308, 12.92*noisy,
                    1.055*noisy**(1/2.4) - .055)
    exposed = Image.fromarray(np.uint8(np.rint(255*srgb)))
    radius_x = int(width*rng.uniform(.065,.12))
    radius_y = int(height*rng.uniform(.11,.21))
    center_x = int(rng.integers(radius_x, width-radius_x))
    center_y = int(rng.integers(radius_y, height-radius_y))
    row, column = np.ogrid[:height,:width]
    distance = ((column-center_x)/radius_x)**2 + ((row-center_y)/radius_y)**2
    weight = np.clip((1-distance)/.55, 0, 1)
    mask = Image.fromarray(np.uint8(255*weight**2*(3-2*weight)))
    sigma = round(height*rng.uniform(.019,.035), 2)
    blurred = exposed.filter(ImageFilter.GaussianBlur(sigma))
    result = Image.composite(blurred, exposed, mask)
    info = dict(center_xy=[center_x,center_y], radii_xy=[radius_x,radius_y],
                sigma_px=sigma, effective_photon_count=photons)
    return result, info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--seed', type=int, default=2026111807)
    args = parser.parse_args()
    files = sorted((args.source/'images').glob('*.png'))
    if not files:
        parser.error('No input PNG images')
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output/'images').mkdir()
    shutil.copytree(args.source/'labels', args.output/'labels')
    sheet = Image.new('RGB',(1000,170*len(files)), 'white')
    draw = ImageDraw.Draw(sheet)
    settings = {}
    for index, path in enumerate(files):
        source = Image.open(path).convert('RGB')
        rng = np.random.default_rng(args.seed+index)
        result, info = augment(source, rng)
        result.save(args.output/'images'/path.name)
        settings[path.name] = info
        for column, preview in enumerate((source,result)):
            preview.thumbnail((490,145))
            offset = (column*500, index*170)
            title = 'Original' if not column else 'Noise + local blur'
            draw.text(offset, f'{path.stem}  {title}', fill='black')
            sheet.paste(preview,(offset[0],offset[1]+18))
    sheet.save(args.output/'comparison.png')
    record = dict(source=str(args.source),seed=args.seed,images=settings)
    (args.output/'effects.json').write_text(json.dumps(record, indent=2))


if __name__ == '__main__':
    main()
