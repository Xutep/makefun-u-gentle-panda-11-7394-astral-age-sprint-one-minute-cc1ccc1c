"""Astral Age entrypoint (make.fun program/v1).

The graded program: it hands in the sheet of stills of the pilot video.
It copies keyframes.jpg (the 8-still sheet made from video.mp4 with the
exact ffmpeg commands in RULES.txt) to /output/entry.png and prints that
path. Standard library only; no network, no video tools needed here.
"""
import os
import shutil


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "entry.png")
    shutil.copyfile(os.path.join(here, "keyframes.jpg"), out)
    print(out)


if __name__ == "__main__":
    main()
