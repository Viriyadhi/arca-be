from pathlib import Path
from typing import BinaryIO, cast

import zstandard

from .capacity import SpaceCheckedWriter, ensure_available_space


def compress_file(
    source_path: Path,
    compressed_path: Path,
    *,
    level: int = 3,
) -> tuple[int, int]:
    compressor = zstandard.ZstdCompressor(
        level=level,
        write_checksum=True,
    )

    with source_path.open("rb") as source_file:
        output_file = compressed_path.open("xb")

        try:
            with output_file:
                original_size, compressed_size = compressor.copy_stream(
                    source_file,
                    # The native helper only calls write; its stub asks for full IO.
                    cast(
                        BinaryIO,
                        cast(
                            object,
                            SpaceCheckedWriter(output_file, compressed_path.parent),
                        ),
                    ),
                )
        except (OSError, zstandard.ZstdError):
            compressed_path.unlink(missing_ok=True)
            raise

    return original_size, compressed_size


def decompress_file(
    compressed_path: Path,
    restored_path: Path,
    *,
    expected_size: int,
) -> int:
    if expected_size < 0:
        raise ValueError("The expected file size cannot be negative.")

    ensure_available_space(restored_path.parent, expected_size)

    decompressor = zstandard.ZstdDecompressor().decompressobj()
    restored_size = 0

    with compressed_path.open("rb") as compressed_file:
        output_file = restored_path.open("xb")

        try:
            with output_file:
                while compressed_chunk := compressed_file.read(4096):
                    restored_chunk = decompressor.decompress(compressed_chunk)
                    restored_size += len(restored_chunk)

                    if restored_size > expected_size:
                        raise ValueError("The rebuilt file is larger than expected.")

                    output_file.write(restored_chunk)

                    if decompressor.eof:
                        if decompressor.unused_data or compressed_file.read(1):
                            raise ValueError("The compressed file contains extra data.")
                        break

                if not decompressor.eof:
                    raise ValueError("The compressed file is incomplete.")

                if restored_size != expected_size:
                    raise ValueError(
                        "The rebuilt file size does not match the saved size."
                    )
        except (OSError, ValueError, zstandard.ZstdError):
            restored_path.unlink(missing_ok=True)
            raise

    return restored_size
