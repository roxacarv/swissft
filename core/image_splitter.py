"""
Image Splitter Engine.

This module contains the core logic for the deterministic image slicing engine.
It handles splitting an image into multiple tiles based on the chosen mode.

Ported from the standalone "Split Img Tool". Shared by the GUI tab
(tabs/image_split_tab.py) and the CLI (`swissft split-image`): keep crop math here.
"""
import os
import zipfile
from dataclasses import dataclass
from typing import Callable, Optional

from PIL import Image, ImageSequence

SPLIT_MODES = ("grid", "fixed", "vertical", "horizontal", "custom")
OUTPUT_FORMATS = ("PNG", "JPEG", "WEBP", "BMP", "GIF")

def load_image(path: str) -> Image.Image:
    """
    Validates file existence, opens the image using Pillow, and returns the image object.

    Parameters:
        path (str): The path to the image file.

    Returns:
        Image.Image: The opened Pillow Image object.

    Raises:
        FileNotFoundError: If the specified path does not exist or is not a file.
        ValueError: If the file cannot be opened as a valid image.

    Notes:
        Aggressively loads the image into memory to detect corruption early.
    """
    if not os.path.exists(path) or not os.path.isfile(path):
        raise FileNotFoundError(f"The path '{path}' does not exist or is not a valid file.")
    try:
        img = Image.open(path)
        img.load()
        return img
    except Exception as e:
        raise ValueError(f"The file at '{path}' could not be opened as a valid image. Details: {e}")

def parse_aspect_ratio(aspect_ratio_input):
    """
    Parses aspect ratio input and returns as float.

    Parameters:
        aspect_ratio_input (str or float): Either "width:height" format or direct float.

    Returns:
        float: Aspect ratio as width/height.

    Raises:
        ValueError: If format is invalid or division by zero.
    """
    if isinstance(aspect_ratio_input, (int, float)):
        if aspect_ratio_input <= 0:
            raise ValueError("Aspect ratio must be greater than 0.")
        return float(aspect_ratio_input)

    if isinstance(aspect_ratio_input, str):
        try:
            if ':' in aspect_ratio_input:
                parts = aspect_ratio_input.split(':')
                if len(parts) != 2:
                    raise ValueError("Aspect ratio must be in 'width:height' format (e.g., '16:9').")
                width, height = float(parts[0]), float(parts[1])
                if width <= 0 or height <= 0:
                    raise ValueError("Aspect ratio components must be greater than 0.")
                return width / height
            else:
                return float(aspect_ratio_input)
        except ValueError as e:
            raise ValueError(f"Invalid aspect ratio format: {e}")

    raise ValueError("Aspect ratio must be a string or number.")

def validate_parameters(rows=None, cols=None, width=None, height=None, overlap=0, tile_width=None, tile_height=None):
    """
    Validates parameters used for splitting the image. Ensures parameters are logically sound.

    Parameters:
        rows (int): Number of rows.
        cols (int): Number of columns.
        width (int): Width of blocks.
        height (int): Height of blocks.
        overlap (int): Overlap amount in pixels.
        tile_width (int): Computed tile width.
        tile_height (int): Computed tile height.

    Returns:
        None: Returns nothing if successful.

    Raises:
        ValueError: If any parameter violates the strict mathematical constraints.

    Notes:
        Prevents division by zero and illogical overlapping scenarios.
    """
    if rows is not None and rows <= 0:
        raise ValueError("Number of rows must be strictly greater than 0 to avoid division by zero.")
    if cols is not None and cols <= 0:
        raise ValueError("Number of columns must be strictly greater than 0 to avoid division by zero.")
    if width is not None and width <= 0:
        raise ValueError("Block width must be strictly greater than 0.")
    if height is not None and height <= 0:
        raise ValueError("Block height must be strictly greater than 0.")
    if overlap < 0:
        raise ValueError("Overlap must be greater than or equal to 0.")
    if tile_width is not None and tile_height is not None:
        if overlap >= tile_width or overlap >= tile_height:
            raise ValueError("Overlap must be strictly less than the tile size.")
    if tile_width is not None and tile_width <= 0:
        raise ValueError("Tile width evaluates to 0 or less, resulting in potential division by zero.")
    if tile_height is not None and tile_height <= 0:
        raise ValueError("Tile height evaluates to 0 or less, resulting in potential division by zero.")

def compute_tile_geometry(image_width: int, image_height: int, mode: str, rows=None, cols=None, width=None, height=None, overlap=0, aspect_ratio=None):
    """
    Computes the tile geometry representing tile dimensions and the necessary matrix shape based on the split mode.

    Parameters:
        image_width (int): The width of the input image.
        image_height (int): The height of the input image.
        mode (str): The split mode ('vertical', 'horizontal', 'grid', 'fixed', 'custom').
        rows (int): Number of rows for 'grid' or 'horizontal' splits.
        cols (int): Number of columns for 'grid' or 'vertical' splits.
        width (int): Block width for 'fixed' or 'custom' split. For 'fixed' mode,
            omitting this (None) makes the tile span the full image width.
        height (int): Block height for 'fixed' split. Omitting this (None) makes
            the tile span the full image height.
        overlap (int): Overlap required in pixels.
        aspect_ratio (str or float): Aspect ratio for 'custom' mode (e.g., "16:9" or 1.777).

    Returns:
        tuple: A tuple containing (tile_width, tile_height, number_of_rows, number_of_columns).

    Raises:
        ValueError: If the mode is invalid or required mode parameters are missing.

    Notes:
        Uses integer division to compute tiles without floating point inaccuracies.
    """
    mode = mode.lower()
    if mode == 'vertical':
        if cols is None:
            raise ValueError("Vertical mode requires 'cols' parameter.")
        validate_parameters(cols=cols)
        tile_width = image_width // cols
        tile_height = image_height
        number_of_rows = 1
        number_of_columns = cols
    elif mode == 'horizontal':
        if rows is None:
            raise ValueError("Horizontal mode requires 'rows' parameter.")
        validate_parameters(rows=rows)
        tile_width = image_width
        tile_height = image_height // rows
        number_of_rows = rows
        number_of_columns = 1
    elif mode == 'grid':
        if rows is None or cols is None:
            raise ValueError("Grid mode requires both 'rows' and 'cols' parameters.")
        validate_parameters(rows=rows, cols=cols)
        tile_width = image_width // cols
        tile_height = image_height // rows
        number_of_rows = rows
        number_of_columns = cols
    elif mode == 'fixed':
        if width is None and height is None:
            raise ValueError("Fixed mode requires at least one of 'width' or 'height'.")
        if width is not None:
            validate_parameters(width=width)
            tile_width = width
        else:
            tile_width = image_width
        if height is not None:
            validate_parameters(height=height)
            tile_height = height
        else:
            tile_height = image_height
        number_of_columns = (image_width + tile_width - 1) // tile_width
        number_of_rows = (image_height + tile_height - 1) // tile_height
    elif mode == 'custom':
        if width is None or aspect_ratio is None:
            raise ValueError("Custom mode requires both 'width' and 'aspect_ratio' parameters.")
        validate_parameters(width=width)
        tile_width = width
        aspect_ratio_float = parse_aspect_ratio(aspect_ratio)
        tile_height = int(tile_width / aspect_ratio_float)
        if tile_height <= 0:
            raise ValueError("Calculated tile height must be greater than 0.")
        validate_parameters(tile_width=tile_width, tile_height=tile_height)
        number_of_columns = (image_width + tile_width - 1) // tile_width
        number_of_rows = (image_height + tile_height - 1) // tile_height
    else:
        raise ValueError(f"Unsupported split mode: {mode}. Supported modes: vertical, horizontal, grid, fixed, custom.")

    validate_parameters(overlap=overlap, tile_width=tile_width, tile_height=tile_height)
    return tile_width, tile_height, number_of_rows, number_of_columns

class AnimatedTile:
    """
    Holds the per-frame crops for a single tile region of an animated source image.

    Notes:
        save_tile() saves this as a multi-frame image instead of a single static crop.
    """
    def __init__(self, frames, durations, loop):
        self.frames = frames
        self.durations = durations
        self.loop = loop

def _extract_animation_frames(image: Image.Image):
    """
    Extracts every frame of an animated image as fully composited RGBA frames.

    Parameters:
        image (Image.Image): The source animated image.

    Returns:
        tuple: (list of RGBA Image.Image frames, list of per-frame durations in ms).

    Notes:
        Uses ImageSequence.Iterator so each frame already accounts for prior
        frame disposal, avoiding ghosting artifacts from partial GIF frames.
    """
    frames = []
    durations = []
    for frame in ImageSequence.Iterator(image):
        frames.append(frame.convert("RGBA"))
        durations.append(frame.info.get("duration", 100))
    return frames, durations

def generate_tiles(image: Image.Image, rows: int, cols: int, tile_width: int, tile_height: int, overlap: int = 0):
    """
    Generates and yields cropped image tiles from the given image based on geometry and overlap.

    Parameters:
        image (Image.Image): The source image.
        rows (int): Number of rows to slice.
        cols (int): Number of columns to slice.
        tile_width (int): The target width of each tile.
        tile_height (int): The target height of each tile.
        overlap (int): The amount of overlap in pixels. Defaults to 0.

    Returns:
        generator: A generator yielding either Image.Image crops, or AnimatedTile
        instances (one per tile) when the source image is animated.

    Raises:
        ValueError: If bounds are improperly evaluated.

    Notes:
        Limits bounding boxes strictly to the dimension of the source image.
    """
    if overlap > 0:
        step_x = tile_width - overlap
        step_y = tile_height - overlap
    else:
        step_x = tile_width
        step_y = tile_height

    is_animated = getattr(image, "is_animated", False) and image.n_frames > 1
    if is_animated:
        source_frames, durations = _extract_animation_frames(image)
        loop = image.info.get("loop", 0)

    for row in range(rows):
        for col in range(cols):
            left = col * step_x
            top = row * step_y
            right = left + tile_width
            bottom = top + tile_height

            right = min(right, image.width)
            bottom = min(bottom, image.height)

            if right <= left or bottom <= top:
                continue

            if is_animated:
                cropped_frames = [frame.crop((left, top, right, bottom)) for frame in source_frames]
                yield AnimatedTile(cropped_frames, durations, loop)
            else:
                yield image.crop((left, top, right, bottom))

def compute_output_size(source_width: int, source_height: int, output_width=None, output_height=None):
    """
    Computes the target size for an optional post-crop resize, preserving aspect ratio.

    Parameters:
        source_width (int): Width of the cropped tile before resizing.
        source_height (int): Height of the cropped tile before resizing.
        output_width (int): Desired output width constraint. Defaults to None (unconstrained).
        output_height (int): Desired output height constraint. Defaults to None (unconstrained).

    Returns:
        tuple or None: (target_width, target_height) if a constraint was given, otherwise None.

    Raises:
        ValueError: If a given constraint is not strictly greater than 0.

    Notes:
        A width-only constraint adapts height, a height-only constraint adapts width, and
        both constraints fit the tile inside that box. Never upscales/crops beyond the source
        aspect ratio, so a tile never gets distorted or cropped further by this step.
    """
    if output_width is None and output_height is None:
        return None
    if output_width is not None and output_width <= 0:
        raise ValueError("Output width must be strictly greater than 0.")
    if output_height is not None and output_height <= 0:
        raise ValueError("Output height must be strictly greater than 0.")

    if output_width is not None and output_height is not None:
        ratio = min(output_width / source_width, output_height / source_height)
    elif output_width is not None:
        ratio = output_width / source_width
    else:
        ratio = output_height / source_height

    return max(1, round(source_width * ratio)), max(1, round(source_height * ratio))

def apply_output_size(tile, output_width=None, output_height=None):
    """
    Resizes a cropped tile (or every frame of an AnimatedTile) to fit within an optional
    width/height box, preserving aspect ratio. Runs after cropping, before saving.

    Parameters:
        tile (Image.Image or AnimatedTile): The cropped tile produced by generate_tiles.
        output_width (int): Desired output width constraint. Defaults to None (unconstrained).
        output_height (int): Desired output height constraint. Defaults to None (unconstrained).

    Returns:
        Image.Image or AnimatedTile: The resized tile, or the original tile unchanged if no
        constraint was given.
    """
    if output_width is None and output_height is None:
        return tile

    if isinstance(tile, AnimatedTile):
        target = compute_output_size(tile.frames[0].width, tile.frames[0].height, output_width, output_height)
        tile.frames = [frame.resize(target, Image.LANCZOS) for frame in tile.frames]
        return tile

    target = compute_output_size(tile.width, tile.height, output_width, output_height)
    return tile.resize(target, Image.LANCZOS)

def save_tile(tile, output_path: str, format: str = "PNG", quality: int = None):
    """
    Saves an image tile to the specified output path using native Pillow functionality.

    Parameters:
        tile (Image.Image or AnimatedTile): The cropped image tile to save.
        output_path (str): The destination file path.
        format (str): The image format (e.g., 'PNG', 'JPEG', 'WEBP'). Defaults to "PNG".
        quality (int): The quality setting for JPEG (1-100). Defaults to None.

    Returns:
        None: Returns nothing if successful.

    Raises:
        OSError: If the file cannot be written to disk.

    Notes:
        Format is case insensitive and mapped natively to Pillow formats.
        AnimatedTile instances are saved as multi-frame GIFs to preserve animation;
        for any other output format only the first frame is saved.
    """
    format_upper = format.upper()
    pillow_format = 'JPEG' if format_upper == 'JPG' else format_upper

    if isinstance(tile, AnimatedTile):
        if pillow_format == 'GIF':
            first_frame, *rest_frames = tile.frames
            first_frame.save(
                output_path,
                format='GIF',
                save_all=True,
                append_images=rest_frames,
                duration=tile.durations,
                loop=tile.loop,
                disposal=2,
            )
            return
        tile = tile.frames[0]

    save_kwargs = {}
    if pillow_format in ['JPEG', 'WEBP'] and quality is not None:
        save_kwargs['quality'] = quality
    if pillow_format == 'JPEG' and tile.mode in ('RGBA', 'P'):
        tile = tile.convert('RGB')

    tile.save(output_path, format=pillow_format, **save_kwargs)

def package_output_zip(file_list: list, output_zip_path: str):
    """
    Packages a list of files into a compressed ZIP archive.

    Parameters:
        file_list (list): A list of file paths (strings) to be zipped.
        output_zip_path (str): The destination path for the resulting ZIP file.

    Returns:
        None: Returns nothing if successful.

    Raises:
        OSError: If the ZIP file cannot be written.

    Notes:
        Uses standard ZIP_DEFLATED compression.
    """
    with zipfile.ZipFile(output_zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
        for file in file_list:
            if os.path.exists(file):
                zipf.write(file, os.path.basename(file))


@dataclass
class SplitParams:
    """All settings for one split run (mirrors the CLI flags)."""
    input: str
    mode: str
    output_dir: str
    rows: Optional[int] = None
    cols: Optional[int] = None
    width: Optional[int] = None
    height: Optional[int] = None
    aspect_ratio: Optional[str] = None
    overlap: int = 0
    output_width: Optional[int] = None
    output_height: Optional[int] = None
    format: Optional[str] = None  # None = same as the input image
    quality: Optional[int] = None
    zip_path: Optional[str] = None  # when set, tiles are packed here and the loose files removed


def default_format(image: Image.Image) -> str:
    fmt = (image.format or "PNG").upper()
    fmt = "JPEG" if fmt == "JPG" else fmt
    return fmt if fmt in OUTPUT_FORMATS else "PNG"


def split_image(params: SplitParams, on_progress: Optional[Callable[[int, int], None]] = None) -> list:
    """
    Runs a full split: load, compute geometry, crop, optional resize, save and optional ZIP.

    Parameters:
        params (SplitParams): The split settings.
        on_progress (callable): Called as on_progress(done, total) after each saved tile.

    Returns:
        list: Paths of the generated files (the ZIP path alone when zip_path is set).

    Notes:
        Tile names follow tile_<row>_<col>.<ext> in grid mode and tile<index>.<ext> otherwise.
    """
    image = load_image(params.input)
    fmt = (params.format or default_format(image)).upper()
    tile_width, tile_height, num_rows, num_cols = compute_tile_geometry(
        image_width=image.width,
        image_height=image.height,
        mode=params.mode,
        rows=params.rows,
        cols=params.cols,
        width=params.width,
        height=params.height,
        overlap=params.overlap,
        aspect_ratio=params.aspect_ratio,
    )
    os.makedirs(params.output_dir, exist_ok=True)

    total = num_rows * num_cols
    saved_files = []
    tiles_generator = generate_tiles(image, num_rows, num_cols, tile_width, tile_height, params.overlap)
    index = 0
    for r in range(num_rows):
        for c in range(num_cols):
            try:
                tile = next(tiles_generator)
            except StopIteration:
                break
            tile = apply_output_size(tile, params.output_width, params.output_height)
            if params.mode == "grid":
                filename = f"tile_{r}_{c}.{fmt.lower()}"
            else:
                filename = f"tile{index}.{fmt.lower()}"
            out_path = os.path.join(params.output_dir, filename)
            save_tile(tile, out_path, format=fmt, quality=params.quality)
            saved_files.append(out_path)
            index += 1
            if on_progress:
                on_progress(index, total)

    if params.zip_path and saved_files:
        package_output_zip(saved_files, params.zip_path)
        for file in saved_files:
            if os.path.exists(file):
                os.remove(file)
        return [params.zip_path]
    return saved_files
