# BattleVision – Speaker Script (Elena)

**CVAI HS26 · Team Skill Issue · Slides 5–9 · about 4 minutes (≈ 3:35 – 7:35) · no demo in this part, Leo does the live demo before**

> Leo ends with the live demo in Owlbear. You take over on slide 5 and explain what happens behind what everyone just saw.
> Keep Owlbear open in the background in case someone asks to see something again.

---

## Slide 5 – How BattleVision works · *0:50*

**Point to the boxes from left to right.**

"Thanks, Leo. You just saw it working. Now I'll show you what happens behind it, in five steps.

**One:** the extension reads the scene from Owlbear: the map, the grid, and the token names and positions. So we never have to find tokens in the pixels.

**Two:** the map goes once to our local Python toolbox. OpenCV scores every grid cell and sends back up to forty possible blockers.

**Three:** they show up in orange, and the DM ticks the real ones.

**Four and five:** the browser checks range and line of sight for each target and draws rings that only the DM can see: green is clear, red is blocked or too far.

In short: the SDK knows the positions, OpenCV looks at the pixels, the browser does the geometry, and **the DM makes the ruling.**"

---

## Slide 6 – Which squares might block? · *0:55*

"You know these steps from the course, so I'll just say why we used each one.

We **crop each grid cell** and leave out a 12 % border, so the grid lines don't count as edges. A small **Gaussian blur** removes pixel noise. **Canny** finds the edges. Then we keep one number per cell: the **edge density**, the share of edge pixels.

Cells above the 80th percentile *of this map* become suggestions, with a small minimum. So the threshold adapts to each map. Cells with a token are skipped, and we keep at most forty.

**Why edges?** Walls and barricades look busy in the artwork, and open floor looks calm. But a busy rug or wood grain looks busy too. That's why the DM confirms. And we need no training data for this."

---

## Slide 7 – What else we used, and what we left out · *0:40*

"**Lab colour plus k-means** groups the cells by colour and texture into four clusters. We use it for an analysis overlay. It's unsupervised, so the groups have no names.

**Hough circles** find round tokens, but only in our fallback for a plain screenshot without Owlbear data.

And we **deliberately didn't use a CNN or YOLO.** We have no labelled battle maps, and *'is this cover?'* is a rules decision, not an object class."

---

## Slide 8 – Range and line of sight · *0:50*

"The last part is plain grid geometry in the browser, using the cells the DM confirmed.

- **Range** is the Chebyshev distance: the bigger of Δx and Δy, times the feet per square. A diagonal counts as one square, like in D&D.
- **Line of sight:** a supercover walk checks *every* cell the line touches. At an exact corner it checks both side cells, so a diagonal can't slip between two blockers.

In the picture, the range is 30 feet. The target at 20 is green. The one at 30 is in range, but the line touches a confirmed cell, so it's red. The one at 45 has a clear line but is too far, so it's red too.

When a token moves, as in Leo's demo, we just read the new positions and redraw. The map isn't analysed again."

*Only if someone asks about walls:* "If a scene already has Owlbear wall objects, we test them directly with a line-crossing check. Our demo map doesn't have any, which is exactly why we need the image analysis."

---

## Slide 9 – Status, limits, next steps · *0:45*

"**It works today** as a local prototype on Owlbear square grids: one attacker, several targets, live green and red rings with a reason.

**Limits:** busy floor art causes false alarms, and we don't handle partial cover, elevation or hiding. To be honest, we don't have accuracy numbers on real maps yet, only controlled tests.

**Next:** label maps we didn't tune on and measure precision and recall. Then test with real DMs, with and without the overlay.

**BattleVision does the routine geometry. The DM makes the ruling.** Thank you, and we're happy to take questions."

---

## Q&A cheat sheet

| Question | Short answer |
|---|---|
| Why no deep learning / YOLO? | No labelled battle maps, and "blocker" is a rules call that depends on the table. The classic pipeline is explainable and needs no training. A labelled set would be the first step towards a learned model. |
| How accurate is it? | We don't know on real maps yet. We only have controlled synthetic checks and four Python helper tests. The next step is labelled unseen maps with precision and recall. |
| Why edge density and not colour? | Colour depends a lot on the map's palette (night, snow, lava). Structure is a more general cue. That's our design reasoning, we haven't measured it yet. Colour + k-means is only used for the analysis overlay. |
| Why the 80th percentile? | It's relative to each map, so a detailed map doesn't flood the result. The 0.08 floor stops calm maps from producing nonsense suggestions. The max of 40 keeps the review short. |
| What does k-means do exactly? | Four clusters over the Lab mean + edge density per cell (k-means++ initialisation). It's for visualisation only and doesn't feed the suggestions. |
| What about Owlbear walls? | If the scene has Owlbear wall objects, a line-crossing test uses them directly. Our demo map has none. The image suggestions are for exactly that case. |
| Where is tracking? | We don't need it: the Owlbear SDK sends positions. Updates are debounced by 350 ms, and the map isn't uploaded again. |
| Where is the data stored? | Only in the memory of the local API. A restart clears it. Nothing changes HP, initiative or conditions. |
| Hough – where? | Only in the screenshot fallback (Gaussian 9×9 → HoughCircles) to suggest token centres. The DM corrects them. |
