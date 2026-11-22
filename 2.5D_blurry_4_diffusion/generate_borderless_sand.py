"""Render heavily degraded 3D register photographs using existing scene and atlas."""

import argparse, copy, importlib.util, json, random, sys, time
from pathlib import Path
import bpy
import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "3D_worker"))
sys.path.insert(0, str(ROOT.parent / "shared"))
from scene import scene_core as worker
from scene import generate_scratch_multi as existing
from digitgen.assets import texture_spec
from digitgen.camera_appearance import process_image, read_png, write_png
from digitgen.export import export_labels, write_json
from digitgen.shear import make_shear_plan, apply_to_file, SHEAR_BUCKETS


def degrade_resolution(path, sensor_width):
    """Simulate low sensor resolution using bilinear down/up sampling, no crop."""
    rgb = read_png(path)
    h, w = rgb.shape[:2]
    target_h = max(1, round(h * sensor_width / w))

    def resize(arr, width, height):
        sh, sw = arr.shape[:2]
        x = (np.arange(width) + 0.5) * sw / width
        y = (np.arange(height) + 0.5) * sh / height
        x = np.clip(x - 0.5, 0, sw - 1)
        y = np.clip(y - 0.5, 0, sh - 1)
        xl = np.floor(x).astype(int)
        xr = np.minimum(xl + 1, sw - 1)
        xw = (x - xl)[None, :, None]
        yl = np.floor(y).astype(int)
        yr = np.minimum(yl + 1, sh - 1)
        yw = (y - yl)[:, None, None]
        upper = arr[yl][:, xl] * (1-xw) + arr[yl][:, xr] * xw
        lower = arr[yr][:, xl] * (1-xw) + arr[yr][:, xr] * xw
        return upper * (1-yw) + lower * yw

    low = resize(rgb.astype(np.float32), sensor_width, target_h)
    write_png(
        path, np.clip(np.rint(resize(low, w, h)), 0, 255).astype(np.uint8)
    )
    return [sensor_width, target_h]


def add_stains(seed, strength):
    """Add seeded spatial surface contamination to the existing glass shader."""
    mat = bpy.data.objects["Continuous_glass_cover"].data.materials[0]
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    output = next(n for n in nodes if n.type == "OUTPUT_MATERIAL")
    existing_surface = output.inputs["Surface"].links[0].from_socket
    coord = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    rng = random.Random(seed)
    mapping.inputs["Location"].default_value = [
        rng.uniform(-15, 15) for _ in range(3)
    ]
    links.new(coord.outputs["Generated"], mapping.inputs["Vector"])
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 18
    noise.inputs["Detail"].default_value = 4
    noise.inputs["Roughness"].default_value = 0.75
    links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.name = "Surface stain coverage"
    ramp.color_ramp.elements[0].position = 0.42
    ramp.color_ramp.elements[1].position = 0.68
    links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    mult = nodes.new("ShaderNodeMath")
    mult.operation = "MULTIPLY"
    mult.inputs[1].default_value = strength
    links.new(ramp.outputs["Color"], mult.inputs[0])
    dust = nodes.new("ShaderNodeBsdfDiffuse")
    dust.name = "Dirty glass deposits"
    dust.inputs["Color"].default_value = (0.25, 0.26, 0.24, 1)
    dust.inputs["Roughness"].default_value = 0.8
    scratch = nodes.get("Seeded hairline surface mask")
    scratch_dust = nodes.new("ShaderNodeMath")
    scratch_dust.operation = "MULTIPLY"
    scratch_dust.inputs[1].default_value = 0.4
    links.new(scratch.outputs["Color"], scratch_dust.inputs[0])
    coverage = nodes.new("ShaderNodeMath")
    coverage.operation = "MAXIMUM"
    distance = nodes.new("ShaderNodeVectorMath")
    distance.operation = "DISTANCE"
    flat = nodes.new("ShaderNodeVectorMath")
    flat.operation = "MULTIPLY"
    flat.inputs[1].default_value = (1, 0.32, 0)
    links.new(coord.outputs["Generated"], flat.inputs[0])
    links.new(flat.outputs[0], distance.inputs[0])
    center = (rng.uniform(.22, .78), rng.uniform(.10, .22), 0)
    distance.inputs[1].default_value = center
    fade = nodes.new("ShaderNodeMapRange")
    fade.inputs["From Max"].default_value = 0.23
    fade.inputs["To Min"].default_value = 1
    fade.inputs["To Max"].default_value = 0
    links.new(distance.outputs["Value"], fade.inputs["Value"])
    patch = nodes.new("ShaderNodeMath")
    patch.operation = "MULTIPLY"
    links.new(fade.outputs[0], patch.inputs[0])
    links.new(mult.outputs[0], patch.inputs[1])
    links.new(patch.outputs[0], coverage.inputs[0])
    links.new(scratch_dust.outputs[0], coverage.inputs[1])
    mix = nodes.new("ShaderNodeMixShader")
    mix.name = "Glass surface contamination"
    links.new(coverage.outputs[0], mix.inputs[0])
    links.new(existing_surface, mix.inputs[1])
    links.new(dust.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], output.inputs["Surface"])


def broaden_surface_scratches(radius):
    """Broaden the existing surface mask before shading and sensor degradation."""
    if not radius:
        return
    node = (
        bpy.data.objects["Continuous_glass_cover"]
        .data.materials[0]
        .node_tree.nodes["Seeded hairline surface mask"]
    )
    image = node.image
    width, height = image.size
    pixels = np.empty(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    pixels = pixels.reshape(height, width, 4)
    mask = pixels[:, :, 0]
    pad = np.pad(mask, radius, mode="edge")
    expanded = mask.copy()
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            if dx * dx + dy * dy <= radius * radius:
                expanded = np.maximum(
                    expanded,
                    pad[
                        radius + dy : radius + dy + height,
                        radius + dx : radius + dx + width,
                    ],
                )
    pixels[:, :, :3] = expanded[:, :, None]
    image.pixels.foreach_set(pixels.ravel())
    image.update()
    image.pack()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--count", type=int, default=5)
    parser.add_argument("--seed", type=int, default=2026111802)
    parser.add_argument("--sensor-width", type=int, default=240)
    parser.add_argument("--blur-percent", type=float, default=50)
    parser.add_argument("--stain-strength", type=float, default=0.85)
    parser.add_argument("--scratch-count", type=int, default=170)
    parser.add_argument(
        "--scratch-width",
        type=int,
        default=2,
        help="Surface scratch mask expansion in pixels (0 to 5)",
    )
    parser.add_argument("--no-shear", action="store_true")
    args = parser.parse_args(
        sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    )
    if (
        not 1 <= args.count <= 20
        or not 60 <= args.sensor_width <= 1200
        or not 0 <= args.blur_percent <= 50
        or not 0 <= args.stain_strength <= 1
        or not 0 <= args.scratch_count <= 500
        or not 0 <= args.scratch_width <= 5
    ):
        parser.error("Parameter outside supported range")
    out = (ROOT / args.output).resolve()
    out.mkdir(parents=True, exist_ok=False)
    for name in ("images", "labels", "metadata"):
        (out / name).mkdir()
    c = existing.scene_config()
    c["seed"] = args.seed
    source = json.loads(worker.SOURCE_PARAMS.read_text())
    rolling = json.loads(worker.ROLLING_ATLAS_CONFIG.read_text())
    atlas = texture_spec(rolling)
    items = existing.make_plan(c)[: args.count]
    for item, shear in zip(
        items,
        make_shear_plan(
            [x["parameters"]["seed"] for x in items], not args.no_shear
        ),
    ):
        item["x_shear"] = shear
    spec = importlib.util.spec_from_file_location(
        "existing_glass_scratch",
        ROOT.parent
        / "3D_worker/experiments/glass_heavy_scratches_001/render.py",
    )
    glass = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(glass)
    write_json(
        out / "config.json",
        {
            "arguments": vars(args),
            "atlas": atlas,
            "x_shear_buckets": [
                {"name": n, "weight": w, "range": [-b, b]}
                for n, w, b in SHEAR_BUCKETS
            ],
            "degradation": (
                "Bilinear downsample/upscale followed by linear-light Gaussian "
                "blur, sensor noise and X shear"
            ),
            "note": "Projected OBBs do not include glass refraction.",
        },
    )
    start = time.monotonic()
    write_json(
        out / "status.json",
        {"state": "rendering", "completed": 0, "total": args.count},
    )
    for index, item in enumerate(items, 1):
        for height in range(360, 496, 5):
            c["resolution"] = [1200, height]
            try:
                (scene, states, regions, resolved, framing) = worker.setup(
                    item,
                    c,
                    source,
                    0.75,
                    ROOT.parent / "shared" / atlas["path"],
                    rolling["geometry"],
                )
                break
            except ValueError:
                continue
        else:
            raise RuntimeError("Could not fit register in camera")
        scene.cycles.samples = 32
        for obj in scene.objects:
            if obj.name.startswith("glass_seat_") or (
                obj.name.startswith("front_review_") and obj.name.endswith("_lip")
            ):
                obj.hide_render = True
        scene.cycles.device = "CPU"
        scene.cycles.use_denoising = True
        scene.cycles.seed = item["parameters"]["seed"]
        scene.render.threads_mode = "FIXED"
        scene.render.threads = 8
        case = {
            "name": "degraded",
            "scratch_count": args.scratch_count,
            "scratch_strength": 0.72,
            "noise_strength": 0.6,
            "seed": item["parameters"]["seed"] + 343,
        }
        glass.apply_glass_effect(
            case,
            {"seed": case["seed"], "scratch_mask_resolution": [1024, 256]},
        )
        broaden_surface_scratches(args.scratch_width)
        add_stains(case["seed"] + 79, args.stain_strength)
        from sandy_glass import configure
        patches, exposure = configure(scene, case["seed"])
        stem = item["sample_id"]
        image = out / "images" / f"{stem}.png"
        label = out / "labels" / f"{stem}.txt"
        scene.render.filepath = str(image)
        bpy.ops.render.render(write_still=True)
        sensor_res = degrade_resolution(image, args.sensor_width)
        processing = {
            "camera_white_balance": [1, 1, 1],
            "postprocess_color_cast": [1, 1, 1],
            "camera_exposure": exposure,
            "contrast": 0.82,
            "blur_percent": args.blur_percent,
            "sensor_noise_std": 0.012,
            "noise_seed": case["seed"] + 3,
        }
        process_image(image, image, processing)
        before = copy.deepcopy(framing)
        regions, framing, affine = apply_to_file(
            image, regions, framing, item["x_shear"]["s"]
        )
        pixels = read_png(image)
        boxes = np.asarray([region["obb_px"] for region in regions])
        left, top = np.floor(boxes.min(axis=(0, 1))).astype(int)
        right, bottom = np.ceil(boxes.max(axis=(0, 1))).astype(int)
        write_png(image, pixels[top:bottom, left:right])
        size = [int(right-left), int(bottom-top)]
        for region in regions:
            for key in ("obb_px", "visible_boundary_px", "physical_slot_obb_px"):
                region[key] = (np.asarray(region[key]) - [left, top]).tolist()
        export_labels(label, [region["obb_px"] for region in regions], size)
        write_json(
            out / "metadata" / f"{stem}.json",
            {
                **item,
                "atlas": atlas,
                "wheel_states": states,
                "resolved_scene": resolved,
                "camera_matrix_world": list(
                    map(list, scene.camera.matrix_world)
                ),
                "pre_shear_resolution": c["resolution"],
                "resolution": size,
                "crop_after_shear_xyxy": list(map(int, (left, top, right, bottom))),
                "image_affine": affine,
                "framing_before_shear": before,
                "framing_before_crop": framing,
                "regions": regions,
                "sensor_resolution": sensor_res,
                "camera_processing": processing,
                "scratch": case,
                "stain_strength": args.stain_strength,
                "sand_clusters": patches,
                "image_sha256": worker.sha(image),
                "label_sha256": worker.sha(label),
                "render": {
                    "engine": "Cycles",
                    "samples": 32,
                    "blender_version": bpy.app.version_string,
                },
            },
        )
        write_json(
            out / "status.json",
            {
                "state": "rendering",
                "completed": index,
                "total": args.count,
                "elapsed_seconds": round(time.monotonic() - start, 1),
            },
        )
        print("DEGRADED_OK", stem, item["digits"], flush=True)
    write_json(
        out / "status.json",
        {
            "state": "complete",
            "completed": args.count,
            "total": args.count,
            "elapsed_seconds": round(time.monotonic() - start, 1),
        },
    )
    print("DEGRADED_COMPLETE", flush=True)


if __name__ == "__main__":
    main()
