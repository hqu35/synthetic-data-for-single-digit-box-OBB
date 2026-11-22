"""Seeded brown deposits on the existing glass, without changing lighting."""

import math
import random

import bpy
from mathutils import Vector


def configure(scene, seed):
    rng = random.Random(seed)
    cover = bpy.data.objects["Continuous_glass_cover"]
    bounds = [Vector(point) for point in cover.bound_box]
    width, height, _ = cover.dimensions
    surface = max(point.z for point in bounds)
    vertices, faces, colors = [], [], []
    palette = [(.07,.021,.005), (.16,.053,.011), (.24,.095,.022)]
    patches = rng.randint(2, 3)
    for _ in range(patches):
        center = rng.uniform(-.34,.34)*width
        level = rng.uniform(-.30,.30)*height
        for _ in range(rng.randint(95, 170)):
            x = rng.gauss(center, width*.012)
            y = rng.gauss(level, height*.030)
            radius = width*rng.uniform(.0014,.005)
            start = len(vertices)
            angle = rng.uniform(0, math.tau)
            for corner in range(5):
                phase = angle + math.tau*corner/5
                vertices.append((x+radius*math.cos(phase),
                                 y+.8*radius*math.sin(phase),surface+.0001))
            mound_height = math.exp(-((x-center)/(width*.015))**2)
            vertices.append((x+.2*radius,y,surface+radius*(.5+2*mound_height)))
            color = rng.randrange(len(palette))
            for corner in range(5):
                faces.append((start+corner,start+(corner+1)%5,start+5))
                colors.append(color)
    mesh = bpy.data.meshes.new("Packed angular grains")
    mesh.from_pydata(vertices, [], faces)
    mound = bpy.data.objects.new("Brown sand deposits",mesh)
    scene.collection.objects.link(mound)
    mound.matrix_world = cover.matrix_world.copy()
    for color in palette:
        material = bpy.data.materials.new("Ochre mineral")
        material.diffuse_color = (*color,1)
        material.use_nodes = True
        mineral = material.node_tree.nodes.get("Principled BSDF")
        mineral.inputs["Base Color"].default_value = (*color,1)
        mineral.inputs["Roughness"].default_value = .94
        mineral.inputs["Specular IOR Level"].default_value = .12
        mesh.materials.append(material)
    for polygon, color in zip(mesh.polygons,colors):
        polygon.material_index = color
    return patches, rng.uniform(-.45,.34)
