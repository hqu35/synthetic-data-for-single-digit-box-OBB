"""Generate the 300-image blurry training dataset in bounded batches."""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
WORKER = HERE.parent
sys.path.insert(0, str(WORKER))
from noisy_exposure import augment

BLENDER = '/Applications/Blender.app/Contents/MacOS/Blender'
COUNT = 300
SEED = 2026111901


def main():
    for name in ('images', 'labels', 'metadata', 'batches'):
        (HERE / name).mkdir(exist_ok=True)
    rng = np.random.default_rng(SEED)
    scales = rng.uniform(.1, 1.0, COUNT)
    for batch in range(15):
        folder = HERE / 'batches' / f'batch_{batch+1:02d}'
        command = [BLENDER, '-b', '--python-exit-code', '1', '-P',
                   str(WORKER/'generate_borderless_sand.py'), '--',
                   '--count', '20', '--seed', str(SEED + batch*1000),
                   '--output', str(folder)]
        subprocess.run(command, check=True)
        for local in range(1, 21):
            index = batch*20 + local
            old = f'{local:06d}'
            name = f'{index:06d}'
            image = Image.open(folder/'images'/f'{old}.png').convert('RGB')
            effect_rng = np.random.default_rng(SEED + 100000 + index)
            image, effects = augment(image, effect_rng)
            width, height = image.size
            scale = float(scales[index-1])
            small = (max(1, round(width*scale)),
                     max(1, round(height*scale)))
            image = image.resize(small, Image.Resampling.BOX)
            image = image.resize((width,height), Image.Resampling.BILINEAR)
            image.save(HERE/'images'/f'{name}.png')
            label = (folder/'labels'/f'{old}.txt').read_text()
            (HERE/'labels'/f'{name}.txt').write_text(label)
            meta = json.loads((folder/'metadata'/f'{old}.json').read_text())
            meta['final_downsample_scale'] = scale
            meta['downsample_resolution'] = small
            meta['additional_noise_and_blur'] = effects
            meta.pop('image_sha256', None)
            (HERE/'metadata'/f'{name}.json').write_text(json.dumps(meta,indent=2))
        status = dict(state='running', completed=(batch+1)*20, total=COUNT)
        (HERE/'status.json').write_text(json.dumps(status,indent=2))
    (HERE/'status.json').write_text(json.dumps(dict(
        state='complete', completed=COUNT, total=COUNT),indent=2))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        (HERE/'failure.txt').write_text(repr(error)+'\n')
        raise
