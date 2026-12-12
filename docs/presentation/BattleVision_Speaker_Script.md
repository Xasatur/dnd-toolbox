# BattleVision | Speaker script

**8 main slides, 10 minutes.** Rehearsal target: 9:10, with 50 seconds spare. Slides 9–10 are backup only. The live workflow below is the current Owlbear extension; slide 4 is the earlier screenshot prototype.

## 1 · BattleVision (0:00–0:40)

> Imagine you’re me. You’re the Dungeon Master, and it’s the goblin’s turn. I check its attack bonus. I look up what it can do. I think, would this goblin charge in, or is it a coward? I’ve got the whole turn planned. Then I look at the map. The player’s out of range. And there’s a barricade in the way. Great. I’ve just made a very detailed plan for doing absolutely nothing. Would’ve been nice to know that before I rolled, right? That’s why we built BattleVision.

*Delivery: build speed through the checklist, then pause after “barricade”. Look up for the punchline. Start speaking before introducing the project.*

## 2 · What happens on a D&D turn? (0:40–1:30)

“If you don’t play D&D: each player controls a character. I run the world and the monsters. We take turns and use a shared map. The pieces you see here are the characters and monsters; we call them tokens. When a player wants to cast a spell at that goblin, I may need to check two things: are they close enough, and is there anything in the way? Owlbear Rodeo gives us a digital table, but it can't tell from the picture alone whether that wooden structure should block sight.”

## 3 · What can we take off the DM’s plate? (1:30–2:35)

“There are three practical options. I can do it by eye: no setup, but I repeat the check every turn. I can draw walls in Owlbear ahead of time: that gives the software exact segments to check, but someone has to create them. Or I can use the image to suggest areas worth reviewing and keep any existing walls. We chose the third option as a hybrid. The DM confirms the terrain once and gets the repeated range and sightline calculations as tokens move. We’re trying to reduce what I have to remember mid-turn. We haven’t measured that reduction yet.”

## 4 · Same Owlbear map, one sightline (2:35–3:35)

“Here is the same scene three times. On the left, take the same approach you would at the table: find Sariel and the goblin, follow the route, and decide whether the structure is in the way. In the middle, the earlier screenshot prototype highlights an edge-heavy region. On the right I’ve told that prototype to treat the region as hard cover, so the sightline turns red. Same image, same two tokens, different decision. That’s the interaction we kept when we moved into Owlbear.”

**Transition:** Show the live Owlbear tab only if the room and panel are ready. Otherwise stay on the slide and use this explanation. The images are not screenshots of the latest extension.

## 5 · From Owlbear to a DM-only overlay (3:35–5:40, including demo)

“The live path uses the Owlbear SDK for the map, square grid, named tokens and any authored walls. That means we don’t need to detect live token positions from pixels. The extension sends a map snapshot to local FastAPI. OpenCV suggests candidate cells, which come back to Owlbear for review. The extension then checks grid distance and obstruction geometry for selected targets and draws rings only the DM can see.”

**Live cues (about 75 seconds, rehearse on the exact map):**

1. Open **DM Toolbox Sync** with a square grid, one map if possible and named tokens on **CHARACTER**. Press **Connect, upload map and suggest blockers**.
2. Point at an orange cell. Say “suggestion.” Uncheck a false positive if there is one and press **Confirm checked blockers**. The orange cells disappear; confirmed cells are still used.
3. Under **Check targets**, choose the attacker and two pre-rehearsed targets if possible. Set a range high enough that the blocked example is not simply too far away. Press **Show target rings on map**.
4. Point to a green ring and one red ring and read the reason in the list. Move a target once, keeping the popover open. The rings update without reuploading the map. If nothing changes, explain the existing output and continue rather than debugging on stage.

## 6 · Why does the tool flag that square? (5:40–7:05)

“We cut the image into Owlbear grid cells and ignore the outer twelve percent on each side of a crop. Otherwise the printed grid can count as a strong edge. A small Gaussian blur reduces fine noise, then Canny marks edges. If 12 of 100 pixels in a crop are marked, its density is 0.12. The threshold is the larger of 0.08 and the map’s 80th-percentile density. After excluding cells occupied by tokens, we keep at most 40 suggestions. The most textured cell might still be an ornate carpet. Lab and k-means give a useful visual grouping in the separate screenshot workflow; the live blocker shortlist is driven by edge density.

“After review, sightline is geometry. We test real wall segments directly. For confirmed cells, we walk the grid between the two tokens. At an exact corner we check both adjacent side cells, so the line cannot slip past a blocker through that corner. Gaussian smoothing and Hough circles still serve the separate screenshot input path.”

## 7 · What works today? (7:05–8:05)

“The local extension can check multiple selected targets and refresh the rings when a token moves. Green means in range and no blocker was found. Red can mean blocked, out of range, or both, so check the status text. Nothing here vetoes an action. The earlier synthetic scene gave us one clear and one blocked route, and the result changed as expected when we moved or removed its wall. There are also four passing Python unit tests for the screenshot and grid helpers. Neither replaces testing the live workflow on varied maps.”

## 8 · With more time (8:05–9:10)

“I’d first label blockers and token-pair sightlines on maps we haven’t used to tune our settings. Then I’d ask DMs to complete the same type of encounter checks with and without BattleVision. I’d measure time and corrections, and ask how much effort it felt like. That would tell us whether we’ve actually made the turn easier. The next product change I’d want is a quick way to add a blocker the image missed and save reviewed cells per map. The payoff is fewer routine checks between a player saying what they want to do and the DM answering.”

### Before going on stage

- Open the local API and extension on the presentation PC; use the same Owlbear room and demo map you rehearsed. See [setup](../battlevision/README.md).
- Choose one obvious clear and one obvious blocked target; set both within the selected range first. Have one movement ready that changes an outcome. If the live tab is unavailable, use slides 4 and 9.
- Don’t frame red as “attack illegal,” orange as an automatically identified wall, or the synthetic demo as a real-map benchmark.
