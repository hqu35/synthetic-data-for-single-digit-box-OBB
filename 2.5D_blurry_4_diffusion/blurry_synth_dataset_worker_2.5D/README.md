# Blurry training dataset

The background job produces 300 images, YOLO OBB labels and metadata.
It uses the borderless sand renderer, noisy exposure, localized blur, and
a final uniformly sampled 0.1–1.0 linear downsampling factor per image.
Images are resized back to their original dimensions. Intermediate batch
renders and metadata are retained under `batches/`.

Generated data and run logs were removed after the run was stopped.
Future runs can use `status.json`, `failure.txt`, and `run.log` for progress.
Run from the repository root with `python3 2.5D_blurry_4_diffusion/blurry_training_dataset/run_dataset.py`.
