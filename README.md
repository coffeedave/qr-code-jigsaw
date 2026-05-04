# QR Code Jigsaw Puzzle Generator

A command-line tool that generates 3D-printable jigsaw puzzle STL files from any URL. The puzzle pieces, when assembled, display a scannable QR code. Pieces are generated using Voronoi tessellation and boolean geometry operations, producing watertight meshes ready for slicing and printing.

## Setup

### Prerequisites

- Python 3.9 or newer
- A 3D slicer (e.g. PrusaSlicer, Bambu Studio, Cura) to prepare STL files for printing

### Installation

1. Clone the repository:

   ```bash
   git clone https://github.com/your-username/qr-code-jigsaw.git
   cd qr-code-jigsaw
   ```

2. Create and activate a virtual environment:

   ```bash
   python -m venv venv

   # macOS / Linux
   source venv/bin/activate

   # Windows
   venv\Scripts\activate
   ```

3. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

4. **(macOS only)** Make the wrapper script executable. This clears macOS Gatekeeper quarantine before each run, preventing a ~3 minute stall that occurs when macOS re-scans venv libraries:

   ```bash
   chmod +x run.sh
   ```

## Usage

```
# macOS (use the wrapper to avoid Gatekeeper stalls)
./run.sh <url> <size> [options]

# Linux / Windows
python create-jigsaw.py <url> <size> [options]
```

### Arguments

| Argument | Required | Description |
|---|---|---|
| `url` | Yes | URL to encode in the QR code |
| `size` | Yes | Puzzle size in mm (e.g. `150`) |
| `--pieces N` | No | Number of jigsaw pieces (default: 24) |
| `--seed N` | No | Voronoi seed for reproducible output (default: random) |
| `-o / --output NAME` | No | Output filename stem (default: derived from URL) |
| `--frame` | No | Generate a frame/tray STL — enabled by default |
| `--no-frame` | No | Skip frame/tray generation |

### Examples

**Basic usage** — generates `123.stl` and `123_frame.stl` in the current directory:

```bash
python create-jigsaw.py https://example.com/product/123 150
```

**Reproducible layout** — use `--seed` to get the same piece shapes every time:

```bash
python create-jigsaw.py https://example.com/product/123 150 --seed 42
```

**Custom output name:**

```bash
python create-jigsaw.py https://example.com/product/123 150 -o my_puzzle
# Produces: my_puzzle.stl and my_puzzle_frame.stl
```

**Large format puzzle without a frame:**

```bash
python create-jigsaw.py https://example.com/product/123 200 --pieces 36 --no-frame
```

**Smaller puzzle with fewer pieces:**

```bash
python create-jigsaw.py https://example.com/product/123 100 --pieces 12
```

> **Tip:** When no `--seed` is given, the script prints the randomly chosen seed. Note it down if you want to reproduce the same piece layout later.

## Output Files

| File | Description |
|---|---|
| `<stem>.stl` | All jigsaw puzzle pieces as a single STL file (separate bodies) |
| `<stem>_frame.stl` | Optional containment tray to hold pieces during assembly |

The output filename stem is derived from the last segment of the URL path (e.g. `https://example.com/product/123` → `123.stl`), or from the `-o` argument if provided.

## 3D Printing Notes

- **Material:** PLA works well. For outdoor use, consider PETG or ASA.
- **Layer height:** 0.15–0.2 mm recommended for clean QR module edges.
- **Infill:** 15–20% is sufficient; the pieces are solid near the surface.
- **No supports needed** — all pieces and the frame are designed to print flat.
- **Frame tolerance:** The frame inner cavity is 1 mm larger than the puzzle on each side, providing clearance for easy assembly.
- **Two-colour printing:** For best QR code readability, print the base in a light colour and pause at 2 mm height to swap to a dark filament for the raised modules.

## How It Works

1. **QR code generation** — the URL is encoded into a QR matrix using high error-correction (level H), giving more redundancy for physical wear.
2. **3D slab construction** — a solid base plate is created, with small raised cubes placed on every dark module. Boolean union merges them into one watertight manifold.
3. **Voronoi tessellation** — random seed points are distributed across the puzzle area using a jittered grid. A Voronoi diagram divides the area into organic-shaped regions, clipped to the puzzle boundary.
4. **Boolean intersection slicing** — each Voronoi region is extruded into a vertical prism, then intersected with the QR slab using manifold3d's boolean engine. This produces a puzzle piece that carries the correct portion of the QR pattern.
5. **Mesh cleanup and export** — tiny fragments are filtered out, normals are fixed, and all pieces are exported as a single multi-body STL file.
