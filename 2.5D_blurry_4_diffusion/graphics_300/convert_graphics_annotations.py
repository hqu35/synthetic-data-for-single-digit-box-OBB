#!/usr/bin/env python3
"""Convert existing graphics corners to YOLO-Pose labels; optionally package images."""

import argparse, json, math
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

p = argparse.ArgumentParser(description=__doc__)
p.add_argument(
    "--annotations", type=Path, required=True, help="Input pitch JSON"
)
p.add_argument(
    "--output-json", type=Path, required=True, help="Converted annotation JSON"
)
p.add_argument(
    "--images-zip", type=Path, help="Original graphics_300 copy.zip"
)
p.add_argument(
    "--output-dataset",
    type=Path,
    help="Output ZIP of images and YOLO labels; requires --images-zip",
)
a = p.parse_args()
if bool(a.images_zip) != bool(a.output_dataset):
    p.error("--images-zip and --output-dataset must be specified together")
data = json.loads(a.annotations.read_text())
records = []
for item in data["annotations"]:
    assert item["corner_order"] == "TL, BL, BR, TR"
    rows = []
    for obj in item["annotations"]:
        assert obj["class_id"] == 0
        points = obj["corners_normalized"]
        assert len(points) == 4
        assert all(
            len(pt) == 2
            and all(math.isfinite(v) and 0 <= v <= 1 for v in pt)
            for pt in points
        )
        xs = [pt[0] for pt in points]
        ys = [pt[1] for pt in points]
        assert max(xs) > min(xs) and max(ys) > min(ys)
        values = [
            (min(xs) + max(xs)) / 2,
            (min(ys) + max(ys)) / 2,
            max(xs) - min(xs),
            max(ys) - min(ys),
        ]
        values += [v for point in points for v in point]
        rows.append("0 " + " ".join(f"{v:.10f}" for v in values))
    assert rows
    records.append(
        {"id": item["id"], "image": item["image"], "yolo_pose_lines": rows}
    )
a.output_json.parent.mkdir(parents=True, exist_ok=True)
a.output_json.write_text(
    json.dumps(
        {
            "dataset": "graphics_300_yolo_pose",
            "count": len(records),
            "corner_order": "TL, BL, BR, TR",
            "format": (
                "class cx cy width height x1 y1 x2 y2 "
                "x3 y3 x4 y4 (normalized)"
            ),
            "annotations": records,
        },
        indent=2,
    )
    + "\n"
)
if a.output_dataset:
    a.output_dataset.parent.mkdir(parents=True, exist_ok=True)
    with (
        ZipFile(a.images_zip) as source,
        ZipFile(a.output_dataset, "w", ZIP_DEFLATED) as dest,
    ):
        for rec in records:
            name = Path(rec["image"]).name
            dest.writestr(
                "graphics_pose_dataset/images/train/" + name,
                source.read("graphics_300 copy/" + rec["image"]),
            )
            dest.writestr(
                "graphics_pose_dataset/labels/train/"
                + Path(name).stem
                + ".txt",
                "\n".join(rec["yolo_pose_lines"]) + "\n",
            )
print("Converted", len(records), "images:", a.output_json)
