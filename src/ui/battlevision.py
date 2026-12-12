"""Streamlit view for the BattleVision screenshot-to-map prototype."""

from __future__ import annotations

import hashlib
import base64
import json
import uuid

import pandas as pd
import streamlit as st

from src.battlevision.adapter import confirmed_position_updates
from src.battlevision.detector import (
    HoughTokenDetector,
    load_screenshot,
    render_grid,
    render_overlay,
)
from src.battlevision.models import GridCalibration, TokenDetection
from src.battlevision.spatial import DISTANCE_RULES, distance_rows, token_positions
from src.battlevision.terrain import (
    analyze_terrain,
    cells_crossed,
    render_blocked_overlay,
    segments_intersect,
    suggested_blocked_cells,
)


def _detections_from_table(
    frame: pd.DataFrame, width: int, height: int
) -> list[TokenDetection]:
    detections = []
    for index, row in frame.iterrows():
        detection_id = row.get("id")
        if pd.isna(detection_id) or not str(detection_id).strip():
            detection_id = f"manual_{uuid.uuid4().hex[:8]}"
        category = str(row.get("category", "unknown"))
        if category not in {"player", "monster", "unknown"}:
            category = "unknown"

        def bounded_int(value, low: int, high: int, default: int) -> int:
            try:
                return max(low, min(high, int(float(value))))
            except (TypeError, ValueError):
                return default

        keep_value = row.get("keep", True)
        keep = False if pd.isna(keep_value) else bool(keep_value)
        label = row.get("label", "")
        if pd.isna(label) or not str(label).strip():
            label = f"Token {index + 1}"
        detections.append(
            TokenDetection(
                id=str(detection_id),
                label=str(label).strip()[:80],
                category=category,
                center_x=bounded_int(row.get("center_x"), 0, width - 1, 0),
                center_y=bounded_int(row.get("center_y"), 0, height - 1, 0),
                radius=bounded_int(row.get("radius"), 1, max(width, height), 20),
                confidence=None,
                keep=keep,
            )
        )
    return detections


def _sync_positions(
    api_call, encounter_id: str, updates: list[dict]
) -> tuple[int, int]:
    succeeded = 0
    failed = 0
    for update in updates:
        result = api_call(
            "PATCH",
            f"/api/encounters/{encounter_id}/participants/{update['participant_id']}",
            json={"map_position": update["map_position"]},
        )
        if result is None:
            failed += 1
        else:
            succeeded += 1
    return succeeded, failed


def render_battlevision(api_call) -> None:
    st.subheader("BattleVision · screenshot analysis")
    st.caption(
        "Use the active Owlbear scene for automatic grid, map, and live token data, or upload a screenshot manually."
    )
    owl_scene = (api_call("GET", "/api/battlevision/owlbear-scene") or {}).get("scene")
    if owl_scene and st.button("Refresh Owlbear data", key="battlevision-refresh-owlbear"):
        st.rerun()
    source_options = ["Upload screenshot"]
    if owl_scene:
        source_options.insert(0, "Latest Owlbear map")
    source_mode = st.radio(
        "Map source", source_options, horizontal=True, key="battlevision-source"
    )
    imported_scene = owl_scene if source_mode == "Latest Owlbear map" else None
    if imported_scene:
        image_cache = st.session_state.get("bv_owlbear_image_cache", {})
        if image_cache.get("snapshot_id") != imported_scene["snapshot_id"]:
            payload = api_call("GET", "/api/battlevision/owlbear-scene/image") or {}
            try:
                image_cache = {
                    "snapshot_id": payload["snapshot_id"],
                    "contents": base64.b64decode(payload["image_base64"], validate=True),
                }
                st.session_state["bv_owlbear_image_cache"] = image_cache
            except (ValueError, KeyError) as error:
                st.error(f"The Owlbear map snapshot is invalid: {error}")
                return
        contents = image_cache["contents"]
        image_name = imported_scene.get("image_name", "owlbear-map.jpg")
        st.caption(
            f"Using {imported_scene.get('scene_name', 'Owlbear scene')}. Grid and token positions come from Owlbear. Press Refresh Owlbear data after moving tokens."
        )
    else:
        uploaded = st.file_uploader(
            "Battlemap screenshot", type=["png", "jpg", "jpeg"], key="battlevision-upload"
        )
        if not uploaded:
            st.info("Or open the Owlbear extension and send its selected map to BattleVision.")
            return
        contents = uploaded.getvalue()
        image_name = uploaded.name

    image_key = hashlib.sha256(contents).hexdigest()[:12]
    if st.session_state.get("bv_image_key") != image_key:
        st.session_state["bv_image_key"] = image_key
        st.session_state["bv_detections"] = []
        st.session_state["bv_revision"] = 0
        st.session_state.pop("bv_analysis_key", None)
        st.session_state.pop("bv_editor_rows", None)
    try:
        image = load_screenshot(contents, image_name)
    except ValueError as error:
        st.error(str(error))
        return
    height, width = image.shape[:2]
    analysis_done = imported_scene is not None or st.session_state.get("bv_analysis_key") == image_key
    st.caption(f"Original resolution: {width} × {height} px")

    detector_col, preview_col = st.columns([0.9, 1.3], gap="large")
    with detector_col:
        st.markdown("#### 1 · Detect circular tokens")
        if imported_scene:
            st.success(f"Owlbear supplied {len(imported_scene.get('tokens', []))} live token positions.")
        else:
            with st.expander("Detection settings", expanded=True):
                min_distance = st.slider("Minimum circle spacing (px)", 10, 200, 36, 2)
                edge_threshold = st.slider("Canny edge threshold", 20, 250, 100, 5)
                accumulator_threshold = st.slider("Circle sensitivity", 10, 100, 30, 1)
                radius_limit = max(3, min(300, max(width, height)))
                min_radius = st.slider(
                    "Smallest token radius (px)",
                    1,
                    radius_limit - 1,
                    min(12, radius_limit - 1),
                    1,
                )
                max_radius = st.slider(
                    "Largest token radius (px)",
                    min_radius + 1,
                    radius_limit,
                    min(max(100, min_radius + 1), radius_limit),
                    1,
                )
            if st.button("Analyse screenshot", type="primary", use_container_width=True):
                detector = HoughTokenDetector(
                    min_distance=min_distance,
                    edge_threshold=edge_threshold,
                    accumulator_threshold=accumulator_threshold,
                    min_radius=min_radius,
                    max_radius=max_radius,
                )
                try:
                    found = detector.detect(image)
                    st.session_state["bv_detections"] = [item.to_dict() for item in found]
                    st.session_state["bv_analysis_key"] = image_key
                    st.session_state["bv_revision"] += 1
                    st.session_state.pop("bv_editor_rows", None)
                    st.toast(
                        f"Found {len(found)} circular candidate(s). Review them before syncing."
                    )
                    st.rerun()
                except Exception as error:
                    st.error(f"Could not analyse the screenshot: {error}")

        st.markdown("#### 2 · Calibrate the square grid")
        if imported_scene:
            cell_size = float(imported_scene["image_grid_dpi"])
            feet_per_cell = float(imported_scene["feet_per_cell"])
            origin_x = float(imported_scene["image_grid_offset_x"])
            origin_y = float(imported_scene["image_grid_offset_y"])
            show_grid = True
            st.caption(f"Automatic Owlbear grid · {feet_per_cell:g} ft per cell")
        else:
            grid_a, grid_b = st.columns(2)
            cell_size = grid_a.number_input(
                "Cell size (px)",
                min_value=1.0,
                max_value=float(max(width, height)),
                value=50.0,
                step=1.0,
            )
            feet_per_cell = grid_b.number_input(
                "Feet per cell", min_value=1.0, max_value=100.0, value=5.0, step=5.0
            )
            origin_a, origin_b = st.columns(2)
            origin_x = origin_a.number_input("Grid origin X (px)", -width, width * 2, 0, 1)
            origin_y = origin_b.number_input(
                "Grid origin Y (px)", -height, height * 2, 0, 1
            )
            show_grid = st.checkbox("Show calibrated grid overlay", value=True)
        distance_label = st.selectbox("Diagonal distance rule", list(DISTANCE_RULES))
        attack_range = st.number_input(
            "Check target range (ft)", 0.0, 1000.0, 30.0, 5.0
        )

    if imported_scene:
        detections = [
            TokenDetection(
                id=str(token["id"]),
                label=str(token["name"]),
                category="unknown",
                center_x=max(0, min(width - 1, int(token["pixel_x"]))),
                center_y=max(0, min(height - 1, int(token["pixel_y"]))),
                radius=max(8, int(cell_size * 0.35)),
                confidence=None,
            )
            for token in imported_scene.get("tokens", [])
        ]
    else:
        detections = [
            TokenDetection(**row) for row in st.session_state.get("bv_detections", [])
        ]
    with preview_col:
        st.markdown("#### 3 · Review detections")
        if not detections and not analysis_done:
            st.image(
                image, caption="Original Owlbear screenshot", use_container_width=True
            )
            st.info(
                "Run analysis to find candidate circles. Hough detections are suggestions; they do not include a calibrated confidence score."
            )

    if not analysis_done:
        return

    calibration = GridCalibration(
        cell_size_pixels=float(cell_size),
        origin_x=float(origin_x),
        origin_y=float(origin_y),
        feet_per_cell=float(feet_per_cell),
    )
    editor_col, overlay_col = st.columns([1.2, 1], gap="large")
    with editor_col:
        if imported_scene:
            st.markdown("#### Owlbear tokens (live positions)")
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Token": item.label,
                            "Grid X": imported_scene["tokens"][index]["grid_x"],
                            "Grid Y": imported_scene["tokens"][index]["grid_y"],
                        }
                        for index, item in enumerate(detections)
                    ]
                ),
                hide_index=True,
                use_container_width=True,
            )
            st.caption("The extension sends changed positions automatically while open; refresh this view to load them.")
        else:
            st.markdown("#### Correct token labels and centres")
            table_rows = st.session_state.get("bv_editor_rows")
            if table_rows is None:
                table_rows = [
                    {
                        "id": item.id,
                        "label": item.label,
                        "category": item.category,
                        "center_x": item.center_x,
                        "center_y": item.center_y,
                        "radius": item.radius,
                        "keep": item.keep,
                    }
                    for item in detections
                ]
            edited = st.data_editor(
                pd.DataFrame(
                    table_rows,
                    columns=["id", "label", "category", "center_x", "center_y", "radius", "keep"],
                ),
                key=f"bv-editor-{image_key}-{st.session_state['bv_revision']}",
                hide_index=True,
                num_rows="fixed",
                use_container_width=True,
                column_config={
                    "id": st.column_config.TextColumn("ID", disabled=True, width="small"),
                    "label": st.column_config.TextColumn("Label"),
                    "category": st.column_config.SelectboxColumn(
                        "Category", options=["unknown", "player", "monster"], required=True
                    ),
                    "center_x": st.column_config.NumberColumn("X px", step=1),
                    "center_y": st.column_config.NumberColumn("Y px", step=1),
                    "radius": st.column_config.NumberColumn("Radius", step=1),
                    "keep": st.column_config.CheckboxColumn("Keep", default=True),
                },
            )
            detections = _detections_from_table(edited, width, height)
            st.session_state["bv_editor_rows"] = [item.to_dict() for item in detections]
            st.caption("Uncheck Keep to remove false positives or edit centres in screenshot pixels.")
            with st.expander("Add a missed token manually"):
                with st.form(f"bv-manual-token-{image_key}", clear_on_submit=True):
                    manual_label = st.text_input("Token label", placeholder="Unknown token")
                    manual_category = st.selectbox(
                        "Category", ["unknown", "player", "monster"],
                        key=f"bv-manual-category-{image_key}",
                    )
                    manual_x_col, manual_y_col, manual_radius_col = st.columns(3)
                    manual_x = manual_x_col.number_input("Centre X px", 0, width - 1, width // 2)
                    manual_y = manual_y_col.number_input("Centre Y px", 0, height - 1, height // 2)
                    manual_radius = manual_radius_col.number_input("Radius px", 1, max(width, height), 20)
                    add_manual = st.form_submit_button("Add token")
                if add_manual:
                    new_detection = TokenDetection(
                        id=f"manual_{uuid.uuid4().hex[:8]}",
                        label=manual_label.strip() or "Unknown token",
                        category=manual_category,
                        center_x=int(manual_x), center_y=int(manual_y),
                        radius=int(manual_radius), confidence=None,
                    )
                    st.session_state["bv_editor_rows"].append(new_detection.to_dict())
                    st.session_state["bv_revision"] += 1
                    st.rerun()

    with overlay_col:
        st.markdown("#### Overlay preview")
        visible = [item for item in detections if item.keep]
        preview_mode = st.radio(
            "Image preview",
            ["Detection overlay", "Original screenshot"],
            horizontal=True,
            key=f"preview-{image_key}",
        )
        preview_image = (
            render_overlay(
                render_grid(image, calibration) if show_grid else image, visible
            )
            if preview_mode == "Detection overlay"
            else image
        )
        st.image(
            preview_image,
            caption="Player · blue | Monster · red | Unknown · yellow",
            use_container_width=True,
        )
        st.caption(
            "Detection confidence: unavailable for the classical Hough detector."
        )

    positions = token_positions(detections, calibration)
    if imported_scene:
        positions = {
            str(token["id"]): (int(token["grid_x"]), int(token["grid_y"]))
            for token in imported_scene.get("tokens", [])
        }
    position_rows = [
        {
            "Token": f"{item.label} [{item.id[-4:]}]",
            "Category": item.category.title(),
            "Grid X": positions[item.id][0],
            "Grid Y": positions[item.id][1],
        }
        for item in detections
        if item.keep
    ]
    st.markdown("#### 4 · Spatial analysis")
    position_col, distance_col = st.columns([1, 1.4])
    with position_col:
        st.caption(
            "Grid coordinates use the calibrated origin as the top-left intersection."
        )
        st.dataframe(
            pd.DataFrame(position_rows), hide_index=True, use_container_width=True
        )
    rows = distance_rows(detections, calibration, DISTANCE_RULES[distance_label])
    with distance_col:
        st.caption(
            f"Distances use {distance_label.lower()} · {feet_per_cell:g} ft per grid cell."
        )
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)

    if attack_range > 0 and visible:
        source_options = {f"{item.label} [{item.id[-4:]}]": item for item in visible}
        source_label = st.selectbox(
            "Show targets within range of",
            list(source_options),
            key=f"range-source-{image_key}",
        )
        source = source_options[source_label]
        source_position = positions[source.id]
        in_range = []
        for target in visible:
            if target.id == source.id:
                continue
            cells = distance_rows(
                [source, target], calibration, DISTANCE_RULES[distance_label]
            )
            distance_feet = cells[0]["Feet"] if cells else 0
            if distance_feet <= attack_range:
                in_range.append(f"{target.label} ({distance_feet:g} ft)")
        st.caption(
            "Potential targets: "
            + (", ".join(in_range) if in_range else "none in range")
        )

    st.markdown("#### 5 · Terrain and line of sight")
    st.caption("Owlbear wall lines are checked directly. Visual obstruction suggestions are automatic and need no cluster setup.")
    cluster_count = 4
    terrain_key = (
        image_key,
        round(calibration.cell_size_pixels, 2),
        round(calibration.origin_x, 2),
        round(calibration.origin_y, 2),
        cluster_count,
    )
    current_terrain = st.session_state.get("bv_terrain_result")
    analyze_now = (
        imported_scene and (not current_terrain or current_terrain.get("key") != terrain_key)
    ) or (
        not imported_scene
        and st.button("Analyze terrain", key=f"terrain-analyze-{image_key}")
    )
    if analyze_now:
        try:
            terrain_cells, terrain_palette = analyze_terrain(
                image, calibration, cluster_count
            )
            st.session_state["bv_terrain_result"] = {
                "key": terrain_key,
                "cells": terrain_cells,
                "palette": terrain_palette,
            }
        except Exception as error:
            st.error(f"Could not analyze terrain: {error}")
    terrain_result = st.session_state.get("bv_terrain_result")
    if terrain_result and terrain_result.get("key") == terrain_key:
        terrain_cells = terrain_result["cells"]
        possible_blockers, edge_threshold = suggested_blocked_cells(terrain_cells)
        st.image(
            render_blocked_overlay(image, calibration, possible_blockers),
            caption="Red cells have unusually dense visual edges; they may be walls, trees, or other obstacles.",
            use_container_width=True,
        )
        st.caption(
            f"Automatic visual pass: {len(possible_blockers)} possible obstruction cells. "
            f"Edge-density threshold {edge_threshold:.2f}; this is a texture heuristic, not semantic recognition."
        )
        if imported_scene and not imported_scene.get("walls"):
            st.info("No Owlbear wall lines were found. The red-cell result is only a visual hint.")
        if len(visible) >= 2:
            token_options = {f"{item.label} [{item.id[-4:]}]": item for item in visible}
            los_from, los_to = st.columns(2)
            from_label = los_from.selectbox(
                "Check line from", list(token_options), key=f"terrain-from-{image_key}"
            )
            to_choices = [label for label in token_options if label != from_label]
            to_label = los_to.selectbox(
                "to", to_choices, key=f"terrain-to-{image_key}"
            )
            first, second = token_options[from_label], token_options[to_label]
            possible_cells_on_path = cells_crossed(
                positions[first.id], positions[second.id], possible_blockers
            )
            wall_segments = imported_scene.get("walls", []) if imported_scene else []
            wall_hits = [
                wall
                for wall in wall_segments
                if segments_intersect(
                    (first.center_x, first.center_y),
                    (second.center_x, second.center_y),
                    (wall["x1"], wall["y1"]),
                    (wall["x2"], wall["y2"]),
                )
            ]
            if wall_hits:
                st.warning(f"Owlbear wall data crosses this line ({len(wall_hits)} segment(s)).")
            elif possible_cells_on_path:
                st.warning(
                    "Possible visual obstruction in "
                    + ", ".join(f"({x}, {y})" for x, y in possible_cells_on_path)
                    + ". Check the map before applying game rules."
                )
            else:
                st.success("No Owlbear wall or visually dense cell crosses this line.")
        else:
            st.info("Keep at least two reviewed tokens to check a line between them.")
    elif terrain_result:
        st.info("The map or grid calibration changed. Analyze terrain again.")

    export = {
        "source": "owlbear_scene" if imported_scene else "owlbear_screenshot",
        "image": {"width": width, "height": height},
        "grid": {
            "type": "square",
            "cell_size_pixels": cell_size,
            "feet_per_cell": feet_per_cell,
            "origin": [origin_x, origin_y],
            "distance_rule": DISTANCE_RULES[distance_label],
        },
        "tokens": [
            {
                **item.to_dict(),
                "position": {"x": positions[item.id][0], "y": positions[item.id][1]},
            }
            for item in detections
            if item.keep
        ],
    }
    st.download_button(
        "Download reviewed map data (JSON)",
        json.dumps(export, indent=2, ensure_ascii=False),
        file_name="battlevision-analysis.json",
        mime="application/json",
    )

    if not visible:
        st.info("Add or keep at least one token before linking it to an encounter.")
        return

    st.markdown("#### 5 · Confirm positions in a Combat Helper encounter")
    encounters = (api_call("GET", "/api/encounters") or {}).get("encounters", [])
    if not encounters:
        st.info(
            "Create an encounter in the Encounters tab before syncing map positions."
        )
        return
    encounter_labels = {
        f"{item['name']} · Round {item['round']}": item["id"] for item in encounters
    }
    encounter_label = st.selectbox(
        "Encounter", list(encounter_labels), key="bv-encounter"
    )
    encounter_id = encounter_labels[encounter_label]
    encounter = api_call("GET", f"/api/encounters/{encounter_id}") or {}
    participants = encounter.get("participants", [])
    if not participants:
        st.info("Add combatants to this encounter before linking tokens.")
        return
    participant_options = {
        f"{item['name']} [{item['id'][:4]}]": item["id"] for item in participants
    }
    matches: dict[str, str] = {}
    assigned: set[str] = set()
    for detection in visible:
        current_key = f"bv-match-{image_key}-{detection.id}"
        current_value = st.session_state.get(current_key, "Not linked")
        choices = ["Not linked"] + [
            label
            for label, participant_id in participant_options.items()
            if participant_id not in assigned
        ]
        if current_value not in choices:
            current_value = "Not linked"
        chosen = st.selectbox(
            f"{detection.label} · {detection.category.title()} · grid {positions[detection.id]}",
            choices,
            index=choices.index(current_value),
            key=current_key,
        )
        participant_id = participant_options.get(chosen)
        if participant_id:
            matches[detection.id] = participant_id
            assigned.add(participant_id)

    st.caption(
        "Sync only patches confirmed map positions. HP, initiative, conditions, and other combat state are preserved."
    )
    updates = confirmed_position_updates(detections, matches, calibration)
    if st.button("Confirm & sync positions", type="primary", disabled=not updates):
        succeeded, failed = _sync_positions(api_call, encounter_id, updates)
        if succeeded:
            st.success(f"Synced {succeeded} confirmed map position(s).")
        if failed:
            st.warning(
                f"{failed} position update(s) failed. Review the API error and retry."
            )
