"""Stop the scheduler and finish processing its second render batch."""

import json
import os
import signal
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from noisy_exposure import augment

pid = int((HERE / 'pid.txt').read_text())
os.kill(pid, signal.SIGSTOP)
batch = HERE / 'batches/batch_02'
while True:
    status_path = batch / 'status.json'
    if status_path.exists():
        status = json.loads(status_path.read_text())
        if status.get('state') == 'complete':
            break
        if status.get('state') == 'failed':
            raise RuntimeError('Second batch failed')
    time.sleep(5)
os.kill(pid, signal.SIGKILL)
scales = np.random.default_rng(2026111901).uniform(.1, 1.0, 300)
for local in range(1, 21):
    index = local + 20
    old, name = f'{local:06d}', f'{index:06d}'
    image = Image.open(batch / 'images' / f'{old}.png').convert('RGB')
    rng = np.random.default_rng(2026211901 + index)
    image, effects = augment(image, rng)
    width, height = image.size
    scale = float(scales[index-1])
    small = (max(1, round(width*scale)), max(1, round(height*scale)))
    image = image.resize(small, Image.Resampling.BOX)
    image = image.resize((width, height), Image.Resampling.BILINEAR)
    image.save(HERE / 'images' / f'{name}.png')
    label = (batch / 'labels' / f'{old}.txt').read_text()
    (HERE / 'labels' / f'{name}.txt').write_text(label)
    meta = json.loads((batch / 'metadata' / f'{old}.json').read_text())
    meta['final_downsample_scale'] = scale
    meta['downsample_resolution'] = small
    meta['additional_noise_and_blur'] = effects
    meta.pop('image_sha256', None)
    (HERE / 'metadata' / f'{name}.json').write_text(json.dumps(meta,indent=2))
(HERE / 'status.json').write_text(json.dumps(dict(
    state='stopped_by_user', completed=40, total=300), indent=2))
