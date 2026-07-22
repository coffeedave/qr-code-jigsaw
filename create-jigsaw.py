#!/usr/bin/env python3
"""
QR Code Jigsaw Puzzle Generator - Boolean Slice Approach

1. Generate complete QR code as single watertight mesh
2. Slice into pieces using Voronoi boundaries as boolean cutters
"""

import argparse
import os
import random
import re
from urllib.parse import urlparse

import manifold3d as m3d
import numpy as np
import qrcode
import trimesh
from scipy.spatial import Voronoi
from shapely.geometry import MultiPolygon, Polygon, box
from shapely.ops import unary_union
from shapely.validation import make_valid

SIZE_MM = 150.0
BASE_HEIGHT = 2.0
QR_HEIGHT = 2.0
NUM_PIECES = 24
PIECE_GAP = 0.5

# Frame/tray configuration
FRAME_TOLERANCE = 1.0      # mm gap around puzzle
FRAME_WALL_THICKNESS = 4.0 # mm
FRAME_WALL_HEIGHT = 5.0    # mm above base (slightly taller than puzzle)
FRAME_BASE_HEIGHT = 2.0    # mm


def generate_qr_matrix(url):
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=1,
        border=2
    )
    qr.add_data(url)
    qr.make(fit=True)
    return np.array(qr.get_matrix(), dtype=bool)


def save_qr_image(url, output_path):
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=10,
        border=4
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    img.save(output_path)
    print(f"  Saved: {output_path} ({os.path.getsize(output_path) // 1024} KB)")


def generate_voronoi_pieces(size, num_points, seed):
    """Generate Voronoi polygons for puzzle pieces"""
    random.seed(seed)
    np.random.seed(seed)
    
    grid_size = int(np.sqrt(num_points)) + 1
    points = []
    cell_size = size / grid_size
    
    for i in range(grid_size):
        for j in range(grid_size):
            if len(points) >= num_points:
                break
            x = (i + 0.5) * cell_size + random.uniform(-cell_size * 0.35, cell_size * 0.35)
            y = (j + 0.5) * cell_size + random.uniform(-cell_size * 0.35, cell_size * 0.35)
            x = max(cell_size * 0.15, min(size - cell_size * 0.15, x))
            y = max(cell_size * 0.15, min(size - cell_size * 0.15, y))
            points.append([x, y])
    
    points = np.array(points[:num_points])
    
    # Boundary points for closed Voronoi
    boundary_points = []
    for t in np.linspace(-size*0.5, size*1.5, 30):
        boundary_points.extend([[-size, t], [2*size, t], [t, -size], [t, 2*size]])
    
    all_points = np.vstack([points, boundary_points])
    vor = Voronoi(all_points)
    bounding_box = box(0, 0, size, size)
    pieces = []
    
    for i in range(len(points)):
        region_idx = vor.point_region[i]
        region = vor.regions[region_idx]
        if -1 in region or len(region) == 0:
            continue
        vertices = [vor.vertices[v] for v in region]
        if len(vertices) >= 3:
            try:
                poly = Polygon(vertices)
                if not poly.is_valid:
                    poly = make_valid(poly)
                if poly.is_valid:
                    clipped = poly.intersection(bounding_box)
                    if not clipped.is_empty and clipped.area > 10:
                        pieces.append(clipped)
            except:
                pass
    return pieces


def trimesh_to_manifold(mesh):
    """Convert trimesh to manifold3d"""
    return m3d.Manifold.from_mesh(m3d.Mesh(
        vert_properties=np.array(mesh.vertices, dtype=np.float32),
        tri_verts=np.array(mesh.faces, dtype=np.uint32)
    ))


def manifold_to_trimesh(manifold):
    """Convert manifold3d to trimesh"""
    mesh_data = manifold.to_mesh()
    return trimesh.Trimesh(
        vertices=mesh_data.vert_properties,
        faces=mesh_data.tri_verts
    )


def create_qr_slab(qr_matrix, qr_scale, base_height, qr_height, size):
    """
    Create complete QR code as single watertight mesh.
    Base plate + raised dark modules with slight overlap to ensure proper union.
    """
    qr_size = qr_matrix.shape[0]
    
    # Start with base plate
    base = m3d.Manifold.cube([size, size, base_height])
    
    # Add raised modules for dark cells
    # Make modules slightly larger and overlapping to ensure proper boolean union
    overlap_xy = 0.1  # mm overlap with adjacent modules
    overlap_z = 0.5   # mm overlap into base
    
    raised_modules = []
    for qr_y in range(qr_size):
        for qr_x in range(qr_size):
            if qr_matrix[qr_y, qr_x]:
                x0 = qr_x * qr_scale - overlap_xy
                y0 = qr_y * qr_scale - overlap_xy
                w = qr_scale + 2 * overlap_xy
                h = qr_height + overlap_z
                
                module = m3d.Manifold.cube([w, w, h])
                module = module.translate([x0, y0, base_height - overlap_z])
                raised_modules.append(module)
    
    # Union all raised modules using binary tree reduction.
    # This keeps mesh complexity low at each step: O(log n) depth vs O(n) for
    # a sequential loop, which stalls badly on smaller puzzles with many modules.
    if raised_modules:
        def tree_union(manifolds):
            while len(manifolds) > 1:
                paired = []
                for i in range(0, len(manifolds) - 1, 2):
                    paired.append(manifolds[i] + manifolds[i + 1])
                if len(manifolds) % 2 == 1:
                    paired.append(manifolds[-1])
                manifolds = paired
            return manifolds[0]

        raised = tree_union(raised_modules)

        # Union with base
        qr_slab = base + raised
    else:
        qr_slab = base
    
    return qr_slab


def create_cutting_prism(polygon, height):
    """Create a vertical prism from a 2D polygon for boolean cutting"""
    if isinstance(polygon, MultiPolygon):
        # Union all parts
        prisms = [create_cutting_prism(p, height) for p in polygon.geoms]
        prisms = [p for p in prisms if p is not None]
        if not prisms:
            return None
        result = prisms[0]
        for p in prisms[1:]:
            result = result + p
        return result
    
    # Get polygon coordinates
    coords = np.array(polygon.exterior.coords)[:-1]  # Remove closing point
    if len(coords) < 3:
        return None
    
    # manifold3d expects CCW winding
    if not polygon.exterior.is_ccw:
        coords = coords[::-1]
    
    # Create 2D cross-section for extrusion
    try:
        cross_section = m3d.CrossSection([coords.tolist()])
        prism = m3d.Manifold.extrude(cross_section, height)
        return prism
    except Exception as e:
        print(f"    Prism creation failed: {e}")
        return None


def slice_qr_into_pieces(qr_slab, pieces, gap, base_height=2.0, qr_height=2.0):
    """
    Slice the QR slab into puzzle pieces using boolean intersection.
    """
    # Total height of the QR slab
    slab_height = base_height + qr_height + 1  # Extra margin

    piece_meshes = []

    for i, piece in enumerate(pieces):
        # Shrink piece slightly for gap between pieces
        shrunk = piece.buffer(-gap / 2)
        if shrunk.is_empty or shrunk.area < 5:
            continue

        # Simplify to reduce vertex count
        shrunk = shrunk.simplify(0.1, preserve_topology=True)
        if shrunk.is_empty:
            continue

        # Create cutting prism
        prism = create_cutting_prism(shrunk, slab_height)
        if prism is None:
            continue

        # Boolean intersection
        try:
            piece_manifold = qr_slab ^ prism  # Intersection

            if piece_manifold.is_empty():
                continue

            # Convert to trimesh
            piece_mesh = manifold_to_trimesh(piece_manifold)

            # Clean up the mesh
            piece_mesh.merge_vertices()

            # Try to fill any holes
            trimesh.repair.fill_holes(piece_mesh)
            trimesh.repair.fix_normals(piece_mesh)

            if len(piece_mesh.faces) > 0:
                piece_meshes.append(piece_mesh)

        except Exception as e:
            print(f"    Piece {i+1} boolean failed: {e}")
            continue

    return piece_meshes


def generate_puzzle(url, seed, output_path, image_path=None, size=150.0, base_height=2.0, qr_height=2.0, num_pieces=24, piece_gap=0.5):
    print(f"\n{'='*60}")
    print(f"URL: {url} | Seed: {seed}")
    print(f"{'='*60}")

    # Generate QR code
    qr_matrix = generate_qr_matrix(url)
    qr_size = qr_matrix.shape[0]
    qr_scale = size / qr_size
    dark_count = np.sum(qr_matrix)
    print(f"QR: {qr_size}x{qr_size}, {qr_scale:.2f}mm/module, {dark_count} dark modules")

    # Save QR image
    if image_path:
        print("Saving QR image...")
        save_qr_image(url, image_path)

    # Create QR slab
    print("Creating QR slab...")
    qr_slab = create_qr_slab(qr_matrix, qr_scale, base_height, qr_height, size)
    print(f"  QR slab created")

    # Generate Voronoi pieces
    print("Generating Voronoi pieces...")
    pieces = generate_voronoi_pieces(size, num_pieces, seed)
    print(f"  {len(pieces)} Voronoi regions")

    # Slice into pieces
    print("Slicing (boolean intersection)...")
    piece_meshes = slice_qr_into_pieces(qr_slab, pieces, piece_gap, base_height, qr_height)
    print(f"  {len(piece_meshes)} pieces created")

    # Combine all pieces
    if not piece_meshes:
        print("ERROR: No pieces created!")
        return None

    combined = trimesh.util.concatenate(piece_meshes)

    # Clean up mesh
    combined.merge_vertices()

    # Split into bodies and filter out tiny fragments
    bodies = combined.split(only_watertight=False)
    min_faces = 50  # Real pieces have 100+ faces
    min_volume = 100  # Real pieces have 1000+ mm³ volume

    good_bodies = []
    for body in bodies:
        if len(body.faces) >= min_faces and abs(body.volume) >= min_volume:
            good_bodies.append(body)

    watertight_pieces = sum(1 for b in good_bodies if b.is_watertight)
    print(f"  Filtered: {len(bodies)} bodies -> {len(good_bodies)} pieces ({watertight_pieces} watertight)")

    # Recombine good bodies
    if not good_bodies:
        print("ERROR: No valid pieces after filtering!")
        return None

    combined = trimesh.util.concatenate(good_bodies)

    # Fix normals
    trimesh.repair.fix_normals(combined)
    trimesh.repair.fix_winding(combined)

    # Verify
    print(f"Result:")
    print(f"  Faces: {len(combined.faces)}")
    print(f"  Watertight: {combined.is_watertight}")
    print(f"  Volume: {combined.volume:.1f} mm³")

    # Export
    combined.export(output_path)
    size_kb = os.path.getsize(output_path) / 1024
    print(f"  Saved: {output_path} ({size_kb:.0f} KB)")

    return {
        'seed': seed,
        'pieces': len(piece_meshes),
        'faces': len(combined.faces),
        'watertight': combined.is_watertight,
        'volume': combined.volume,
        'file_kb': size_kb
    }


def create_frame(output_path, size=150.0, piece_gap=0.5, frame_tolerance=1.0, frame_wall_thickness=4.0, frame_wall_height=5.0, frame_base_height=2.0):
    """
    Create a tray/frame for assembling the puzzle.
    Uses boolean subtraction: outer box minus inner cavity.
    """
    print(f"\n{'='*60}")
    print("Creating puzzle frame/tray")
    print(f"{'='*60}")

    # Calculate dimensions
    # Edge pieces are inset by gap/2 on each outer side, so actual assembled
    # puzzle size is (size - piece_gap). Add tolerance on top of that.
    actual_puzzle_size = size - piece_gap
    inner_size = actual_puzzle_size + frame_tolerance
    outer_size = inner_size + (frame_wall_thickness * 2)
    total_height = frame_base_height + frame_wall_height

    print(f"  Inner cavity: {inner_size} x {inner_size} mm")
    print(f"  Outer size: {outer_size} x {outer_size} mm")
    print(f"  Total height: {total_height} mm")

    # Create outer box
    outer = m3d.Manifold.cube([outer_size, outer_size, total_height])

    # Create inner cavity (to subtract)
    # Cavity starts at wall thickness inset, base height up, and goes through top
    cavity = m3d.Manifold.cube([inner_size, inner_size, frame_wall_height + 1])  # +1 to cut through top
    cavity = cavity.translate([frame_wall_thickness, frame_wall_thickness, frame_base_height])
    
    # Boolean subtraction
    frame = outer - cavity
    
    print(f"  Manifold volume: {frame.volume():.1f} mm³")
    
    # Convert to trimesh
    mesh_data = frame.to_mesh()
    tm = trimesh.Trimesh(
        vertices=np.array(mesh_data.vert_properties),
        faces=np.array(mesh_data.tri_verts)
    )
    
    trimesh.repair.fix_normals(tm)
    
    print(f"  Faces: {len(tm.faces)}")
    print(f"  Watertight: {tm.is_watertight}")
    
    tm.export(output_path)
    size_kb = os.path.getsize(output_path) / 1024
    print(f"  Saved: {output_path} ({size_kb:.1f} KB)")
    
    return tm.is_watertight


def make_output_stem(url, output_arg):
    """Derive a filesystem-safe output stem from the URL or user-provided name."""
    if output_arg:
        return os.path.splitext(output_arg)[0]
    parsed = urlparse(url)
    path_part = parsed.path.strip('/')
    last_segment = path_part.split('/')[-1] if path_part else ''
    raw = last_segment or parsed.hostname or 'qr_puzzle'
    safe = re.sub(r'[^a-zA-Z0-9_-]', '_', raw)
    safe = re.sub(r'_+', '_', safe).strip('_')
    return safe or 'qr_puzzle'


def _fmt_num(value):
    """Format a number for a filename: drop trailing zeros, use 'p' for the decimal point."""
    text = f'{value:g}'
    return text.replace('.', 'p')


def add_metadata_suffix(stem, size, pieces, seed, qr_height):
    """Append the parameters needed to reproduce the puzzle to the filename stem.

    Encodes size, piece count, seed, and QR height so a puzzle can be regenerated
    from its filename alone (the URL itself is carried by the QR code / PNG).
    Example: mysite_150mm_p24_s12345_qr2.stl
    """
    return (
        f'{stem}'
        f'_{_fmt_num(size)}mm'
        f'_p{pieces}'
        f'_s{seed}'
        f'_qr{_fmt_num(qr_height)}'
    )


METADATA_RE = re.compile(
    r'_(?P<size>[0-9p]+)mm'
    r'_p(?P<pieces>\d+)'
    r'_s(?P<seed>\d+)'
    r'_qr(?P<qr_height>[0-9p]+)'
    r'$'
)


def parse_metadata_stem(stem):
    """Parse a metadata-encoded stem back into puzzle parameters.

    Returns a dict of {size, pieces, seed, qr_height} or None if the stem does
    not carry an encoded metadata suffix. Inverse of add_metadata_suffix.
    """
    match = METADATA_RE.search(stem)
    if not match:
        return None
    return {
        'size': float(match.group('size').replace('p', '.')),
        'pieces': int(match.group('pieces')),
        'seed': int(match.group('seed')),
        'qr_height': float(match.group('qr_height').replace('p', '.')),
    }


def main():
    parser = argparse.ArgumentParser(
        prog='create-jigsaw',
        description='Generate 3D-printable STL jigsaw puzzle files from a QR code URL.'
    )
    parser.add_argument('url', help='URL to encode in the QR code')
    parser.add_argument('size', type=float, help='Puzzle size in mm (e.g. 150)')
    parser.add_argument(
        '--pieces', type=int, default=NUM_PIECES, metavar='N',
        help=f'Number of jigsaw pieces (default: {NUM_PIECES})'
    )
    parser.add_argument(
        '--seed', type=int, default=None, metavar='N',
        help='Voronoi seed for reproducible output (default: random)'
    )
    parser.add_argument(
        '-o', '--output', default=None, metavar='NAME',
        help='Output filename stem (default: derived from URL)'
    )
    parser.add_argument(
        '--frame', action=argparse.BooleanOptionalAction, default=True,
        help='Generate frame/tray STL (default: yes)'
    )
    parser.add_argument(
        '--frame-tolerance', type=float, default=FRAME_TOLERANCE, metavar='MM',
        help=f'Clearance between puzzle and frame inner wall in mm (default: {FRAME_TOLERANCE})'
    )
    parser.add_argument(
        '--qr-height', type=float, default=QR_HEIGHT, metavar='MM',
        help=f'Height of raised QR modules above base plate in mm (default: {QR_HEIGHT})'
    )

    args = parser.parse_args()
    seed = args.seed if args.seed is not None else random.randint(0, 2**31 - 1)
    stem = make_output_stem(args.url, args.output)
    # Encode reproduction parameters into the filename (skip if already present,
    # e.g. when regenerating from a metadata-named file).
    if not parse_metadata_stem(stem):
        stem = add_metadata_suffix(stem, args.size, args.pieces, seed, args.qr_height)
    puzzle_path = stem + '.stl'
    frame_path = stem + '_frame.stl'
    image_path = stem + '.png'

    print(f"URL:    {args.url}")
    print(f"Size:   {args.size} mm")
    print(f"Pieces: {args.pieces}")
    print(f"Seed:   {seed}  (use --seed {seed} to reproduce this layout)")
    print(f"Output: {puzzle_path}")
    if args.frame:
        print(f"Frame:  {frame_path}")
    print(f"Image:  {image_path}")

    result = generate_puzzle(
        url=args.url,
        seed=seed,
        output_path=puzzle_path,
        image_path=image_path,
        size=args.size,
        num_pieces=args.pieces,
        qr_height=args.qr_height,
    )

    if args.frame:
        create_frame(output_path=frame_path, size=args.size, piece_gap=PIECE_GAP, frame_tolerance=args.frame_tolerance)

    if result:
        wt = "yes" if result['watertight'] else "NO - may need repair in slicer"
        print(f"\nDone.")
        print(f"  Puzzle: {puzzle_path} ({result['file_kb']:.0f} KB, watertight: {wt})")
        if args.frame:
            print(f"  Frame:  {frame_path}")
        print(f"  Image:  {image_path}")


if __name__ == "__main__":
    main()