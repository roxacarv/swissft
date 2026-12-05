"""Linha de comando do Swissft. Sem argumentos o `swissft.py` abre a interface gráfica.

    swissft split-image foto.png --mode grid --rows 2 --cols 2 --output-dir pedacos
"""
import argparse
import sys

from core.image_splitter import OUTPUT_FORMATS, SPLIT_MODES, SplitParams, split_image


def _split_image(args) -> int:
    params = SplitParams(
        input=args.input, mode=args.mode, output_dir=args.output_dir, rows=args.rows, cols=args.cols,
        width=args.width, height=args.height, aspect_ratio=args.aspect_ratio, overlap=args.overlap,
        output_width=args.output_width, output_height=args.output_height,
        format=args.format.upper() if args.format else None, quality=args.quality,
        zip_path=args.zip,
    )
    try:
        files = split_image(params, lambda done, total: print(f"\r{done}/{total} pedaços", end="", flush=True))
    except Exception as exc:  # noqa: BLE001
        print(f"\n[ERRO] {exc}", file=sys.stderr)
        return 1
    print()
    print(f"ZIP salvo em {files[0]}" if args.zip else f"{len(files)} pedaços salvos em {args.output_dir}")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="swissft", description="Swissft — ferramentas de vídeo, imagem e PDF.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("split-image", help="Divide uma imagem em pedaços.")
    p.add_argument("input", help="Imagem de entrada.")
    p.add_argument("--mode", required=True, choices=SPLIT_MODES, help="Modo de divisão.")
    p.add_argument("--rows", type=int, help="Linhas (grid/horizontal).")
    p.add_argument("--cols", type=int, help="Colunas (grid/vertical).")
    p.add_argument("--width", type=int, help="Largura do pedaço (fixed/custom).")
    p.add_argument("--height", type=int, help="Altura do pedaço (fixed).")
    p.add_argument("--aspect-ratio", help="Proporção no modo custom (ex.: 16:9).")
    p.add_argument("--overlap", type=int, default=0, help="Sobreposição em pixels.")
    p.add_argument("--output-width", type=int, help="Redimensiona cada pedaço para esta largura (mantém proporção).")
    p.add_argument("--output-height", type=int, help="Redimensiona cada pedaço para esta altura (mantém proporção).")
    p.add_argument("--format", type=str.upper, choices=OUTPUT_FORMATS + ("JPG",),
                   help="Formato de saída (padrão: o da imagem).")
    p.add_argument("--quality", type=int, help="Qualidade 1-100 (JPEG/WEBP).")
    p.add_argument("--output-dir", "--output_dir", default=".", help="Pasta dos pedaços.")
    p.add_argument("--zip", metavar="ARQUIVO.zip", help="Empacota os pedaços neste ZIP (e apaga os soltos).")
    p.set_defaults(func=_split_image)

    args = parser.parse_args(argv)
    return args.func(args)
