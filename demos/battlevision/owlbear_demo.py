"""BattleVision | Owlbear screenshot demo, separate from the DM Toolbox."""
from pathlib import Path
import argparse
import json
import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
cv.setNumThreads(1)

def analyze(rgb):
    # Course techniques: Gaussian smoothing, Hough circle voting and Canny.
    gray = cv.GaussianBlur(cv.cvtColor(rgb, cv.COLOR_RGB2GRAY), (5, 5), 1)
    # This profile assumes roughly 100 px tokens in the supplied capture.
    found = cv.HoughCircles(gray, cv.HOUGH_GRADIENT, 1, 90,
                            param1=100, param2=38, minRadius=38, maxRadius=57)
    tokens = [] if found is None else sorted(
        np.rint(found[0]).astype(int).tolist(), key=lambda c: c[0])
    edges = cv.Canny(gray, 55, 135)
    zones = []
    if len(tokens) == 2:
        (ax, ay, ar), (bx, by, br) = tokens
        # Look at consecutive 24-pixel sections along the sightline,
        # excluding the tokens. Score the edge density in a +/-24 px band.
        if bx - ax > ar + br + 24:
            for x0 in range(ax + ar + 5, bx - br - 5, 24):
                x1 = min(x0 + 24, bx - br - 5)
                xc = (x0 + x1) / 2
                cy = round(ay + (by - ay) * (xc - ax) / (bx - ax))
                y0, y1 = max(0, cy - 24), min(edges.shape[0], cy + 25)
                density = float(np.mean(edges[y0:y1, x0:x1] != 0))
                zones.append((x0, y0, x1, y1, round(density, 3)))
    groups = []
    for i, zone in enumerate(zones):
        if zone[4] >= 0.16:
            if not groups or groups[-1][-1] != i - 1:
                groups.append([])
            groups[-1].append(i)
    runs = [g for g in groups if len(g) >= 3]
    # This measures texture, not whether the depicted surface blocks vision.
    return tokens, edges, zones, runs

def overlay(rgb, tokens, zones, runs, mark_cover):
    base = Image.fromarray(rgb).convert("RGBA")
    layer = Image.new("RGBA", base.size)
    draw = ImageDraw.Draw(layer)
    for group in runs:
        for i in group:
            x0, y0, x1, y1, _ = zones[i]
            draw.rectangle((x0, y0, x1, y1), fill=(255,175,48,75),
                           outline=(255,190,80,230), width=2)
    if len(tokens) == 2:
        (ax, ay, _), (bx, by, _) = tokens
        col = (255,92,100,255) if mark_cover and runs else (230,231,247,255)
        draw.line((ax, ay, bx, by), fill=col, width=4)
    for x, y, r in tokens:
        draw.ellipse((x-r, y-r, x+r, y+r), outline=(62,220,245,255), width=4)
        draw.ellipse((x-4,y-4,x+4,y+4), fill=(62,220,245,255))
    return Image.alpha_composite(base, layer).convert("RGB")

def launch(rgb, tokens, edges, zones, runs):
    import tkinter as tk
    from tkinter import ttk
    from PIL import ImageTk
    app = tk.Tk()
    app.title("BattleVision | Owlbear Rodeo screenshot demo")
    app.geometry("1030x850")
    app.minsize(700, 550)
    head = ttk.Frame(app, padding=12)
    head.pack(fill="x")
    ttk.Label(head, text="BattleVision: pixels to line of sight",
              font=("Segoe UI", 21, "bold")).pack(anchor="w")
    ttk.Label(head, text="Owlbear screenshot only  |  No scene metadata  |  No changes to DM Toolbox").pack(anchor="w")
    tabs = ttk.Notebook(app)
    tabs.pack(fill="both", expand=True, padx=12, pady=(0,12))
    scene = ttk.Frame(tabs, padding=8)
    tabs.add(scene, text="1  Detection & sightline")
    input_tab = ttk.Frame(tabs, padding=8)
    tabs.add(input_tab, text="2  Original map")
    edge_tab = ttk.Frame(tabs, padding=8)
    tabs.add(edge_tab, text="3  Canny edges")
    code_tab = ttk.Frame(tabs, padding=8)
    tabs.add(code_tab, text="4  Full Python program")
    status = ttk.Label(scene, wraplength=920, font=("Segoe UI", 11, "bold"))
    status.pack(anchor="w")
    cover = tk.BooleanVar(value=False)
    controls = ttk.Frame(scene)
    controls.pack(fill="x", pady=(5,5))
    ttk.Label(controls, text="Cyan = Hough circles. Amber = textured region (not a classified wall).").pack(anchor="w")
    view = ttk.Label(scene, anchor="center")
    orig = ttk.Label(input_tab, anchor="center")
    edge_view = ttk.Label(edge_tab, anchor="center")
    def panel(lab, parent, picture):
        copy = picture.copy()
        copy.thumbnail((max(100,parent.winfo_width()-25),
                        max(100,parent.winfo_height()-(97 if parent is scene else 20))))
        lab.ref = ImageTk.PhotoImage(copy)
        lab.configure(image=lab.ref)
    def refresh(*_):
        if len(tokens) != 2:
            wording = f"{len(tokens)} circle candidates. Two required for this demo."
        elif runs and cover.get():
            wording = "Sariel to Goblin: BLOCKED under the GM's declared hard-cover assumption."
        elif runs:
            wording = "Sariel to Goblin: potential obstruction. The image alone does not establish blocking."
        else:
            wording = "No sustained edge cluster found. Visibility remains unverified."
        status.config(text=wording)
        panel(view, scene, overlay(rgb, tokens, zones, runs, cover.get()))
        if input_tab.winfo_ismapped():
            panel(orig, input_tab, Image.fromarray(rgb))
        if edge_tab.winfo_ismapped():
            panel(edge_view, edge_tab, Image.fromarray(edges))
    ttk.Checkbutton(controls, text="GM assumption: treat the highlighted feature as hard cover",
                    variable=cover, command=refresh).pack(anchor="w")
    for lab in (view, orig, edge_view):
        lab.pack(expand=True, fill="both")
    src = tk.Text(code_tab, wrap="none", font=("Consolas", 11))
    scroll = ttk.Scrollbar(code_tab, command=src.yview)
    src.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    src.pack(side="left", fill="both", expand=True)
    src.insert("1.0", Path(__file__).read_text(encoding="utf-8"))
    src.configure(state="disabled")
    tabs.bind("<<NotebookTabChanged>>", refresh)
    for tab in (scene, input_tab, edge_tab):
        tab.bind("<Configure>", refresh)
    app.mainloop()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="Run checks without opening the window.")
    args = parser.parse_args()
    rgb = cv.cvtColor(cv.imread(str(ROOT / "Owlbear Input.png")), cv.COLOR_BGR2RGB)
    tokens, edges, zones, runs = analyze(rgb)
    if args.verify:
        assert len(tokens) == 2
        expected = [(160,493), (576,497)]  # visual annotation, not an input
        assert all(np.hypot(x-ex,y-ey) < 6 for (x,y,_),(ex,ey) in zip(tokens,expected))
        assert runs and any(zones[g[0]][0] < 360 < zones[g[-1]][2] for g in runs)
        blank = np.full_like(rgb, 105)
        assert not analyze(blank)[0] and not analyze(blank)[3]
        print(json.dumps({"token_circles":tokens,
                          "edge_runs_x":[[zones[g[0]][0],zones[g[-1]][2]] for g in runs],
                          "blocking":"conditional on GM declaring hard cover",
                          "verification":"exact supplied screenshot and blank-image negative control"}))
        return
    launch(rgb, tokens, edges, zones, runs)

if __name__ == "__main__":
    main()


