# BattleVision demos

These standalone demos illustrate the CVAI experiments alongside the integrated toolbox. They do not connect to Owlbear, call the API, or write to encounter data.

## Synthetic, repeatable demo

From the repository root, with the project virtual environment installed:

```powershell
.\.venv\Scripts\python.exe -B demos\battlevision\demo.py
```

This writes a synthetic input, Canny edge image, annotated output, and `results.json` beside the script. It reuses the repository Hough circle detector and line intersection logic. The wall baseline pairs nearby, long vertical edges found with Canny and probabilistic Hough; it is not semantic segmentation.

The synthetic checks verify three token centres within 5 px, one wall, one blocked and one clear sightline. Moving the wall moves the detected line, and removing it makes both sightlines clear. These are controlled checks, not real-map accuracy estimates.

To try another image, add `--image <path> --out <output-folder>`. Current settings target circular tokens and high-contrast vertical walls; record false positives and misses, and tune only on development maps before evaluating on held-out maps.

## Owlbear screenshot demonstration

Run `Open Owlbear Demo.cmd` from Explorer, or from the repository root:

```powershell
.\.venv\Scripts\python.exe -B demos\battlevision\owlbear_demo.py
```

This opens a small viewer for the included Owlbear screenshot. It applies Gaussian smoothing, Hough circle detection, and Canny edge analysis, then lets the presenter toggle an explicitly labeled GM assumption that a highlighted feature counts as hard cover. Edge texture alone does not establish that a feature blocks sight.

The supplied screenshot is a single example, not an evaluation set. The detector settings are tuned for its approximate token size and contrast. Do not treat its output as measured accuracy or general terrain recognition.
