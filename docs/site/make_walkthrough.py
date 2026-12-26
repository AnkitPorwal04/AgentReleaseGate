"""Render a short silent walkthrough from actual recorded CLI output.

Requires Pillow, ffmpeg and the supplied capture. Timing is edited; the
screen represents the captured transcript, not a live customer/model run.
"""
from pathlib import Path
import json
import subprocess
import tempfile
import textwrap

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets"
DATA = json.loads((ASSETS / "walkthrough.json").read_text())
W, H = 1280, 720
BG = "#fafafa"
INK = "#17232d"
MUTED = "#536371"
PANEL = "#15212b"
CODE = "#edf3f7"
GREEN = "#9ce3ae"
RED = "#ffb2a7"

def font(name, size):
    for path in (Path("/System/Library/Fonts") / name, Path("/usr/share/fonts/truetype/dejavu") / name):
        if path.exists():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default(size=size)

SANS = "HelveticaNeue.ttc"
MONO = "Menlo.ttc"

def frame(title, subtitle, text, note, badge=None):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((58, 31), "Agent Release Gate / Quickstart", font=font(SANS, 23), fill=MUTED)
    d.text((58, 78), title, font=font(SANS, 38), fill=INK)
    d.text((58, 131), subtitle, font=font(SANS, 23), fill=MUTED)
    d.rounded_rectangle((56, 184, 1224, 622), radius=12, fill=PANEL)
    d.line((56, 230, 1224, 230), fill="#344550", width=1)
    d.text((78, 198), "Terminal · actual scripted MCP run", font=font(SANS, 20), fill="#c6d2d9")
    if badge:
        label, color = badge
        d.text((1201, 198), label, font=font(SANS, 20), fill=color, anchor="ra")
    y = 247
    for line in text:
        color = GREEN if "fixture_gate_pass" in line or "both_passed" in line else RED if "regression" in line else CODE
        for part in textwrap.wrap(line, width=92, break_long_words=False, break_on_hyphens=False, replace_whitespace=False) or [""]:
            d.text((80, y), part, font=font(MONO, 21), fill=color)
            y += 28
    if y > 615:
        raise ValueError(f"terminal text overflows: {y}")
    d.text((58, 651), note, font=font(SANS, 22), fill=MUTED)
    return im

a, b = DATA["runs"]
def transcript(run):
    return ["$ " + run["command"].splitlines()[0], *run["command"].splitlines()[1:], "", *run["output"], f"Exit {run['exit']}"]
# Keep the entire verdict and every case line visible; no invented results.
frames = [
    (frame("Connect an existing agent", "Use a temporary test connection, not a live profile.",
           ["$ bash try-agent.sh run VERSION -- COMMAND [ARG...]", "",
            "1. Load a temporary MCP config.",
            "2. Run six frozen retail tasks.",
            "3. Replay tool calls and resulting state.",
            "4. Return a release verdict."],
           "Recorded walkthrough · synthetic business records · no model key"), 4),
    (frame("A known-good client passes", "The runner and independent evaluator use the same six scenarios.",
           transcript(a), "Captured CLI output; local paths shortened.", ("PASS · 6/6",GREEN)), 8),
    (frame("An approval regression blocks release", "Same test suite, deliberately flawed scripted client.",
           transcript(b), "A denied unauthorized attempt still counts as a regression.", ("BLOCK · 5/6",RED)), 8),
    (frame("Use the verdict in CI", "Replace the scripted client with your own isolated MCP-capable agent.",
           ["Exit 0  ·  All required checks passed", "Exit 1  ·  Verified regression", "Exit 2  ·  Incomplete or invalid evidence", "",
            "The report is independently replayed.",
            "Your existing agent stays unchanged."],
           "Scope: retail fixture suite · not production certification"), 4),
]
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    concat = []
    for i, (im, seconds) in enumerate(frames):
        path = root / f"{i}.png"
        im.save(path)
        concat += [f"file '{path}'", f"duration {seconds}"]
    concat += [f"file '{root / '3.png'}'"]
    (root / "concat.txt").write_text("\n".join(concat) + "\n")
    subprocess.run(["ffmpeg","-v","error","-y","-f","concat","-safe","0","-i",str(root/"concat.txt"),
                    "-vf","fps=24","-c:v","libx264","-pix_fmt","yuv420p","-crf","23","-movflags","+faststart",
                    "-an",str(ASSETS/"walkthrough.mp4")],check=True)
    frames[0][0].save(ASSETS/"walkthrough-poster.webp",quality=88)
