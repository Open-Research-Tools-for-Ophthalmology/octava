
import tkinter as tk
from tkinter import ttk, messagebox
import weakref
import numpy as np
from PIL import Image, ImageTk
from modules.manual_vessel import apply_manual_vessels

def open_manual_vessel(canvas):
    source = getattr(canvas, "original_img", None)

    if source is None:
        messagebox.showwarning(
            "Manual Vessel Correction",
            "Please load an image first."
        )
        return

    h, w = source.shape

    # Only use the unedited automatic mask from this image and mode.
    # Never guess from canvas.binary_image: it can be stale or already edited.
    automatic_mask = None
    cached = getattr(canvas, "manual_vessel_preview", None)
    image_mode = canvas.img_type_var.get()
    prebinary = getattr(canvas, "prebinary_var", None)
    if cached is not None and not (prebinary is not None and prebinary.get()):
        cached_source, cached_mode, cached_mask = cached
        if (cached_source() is source and cached_mode == image_mode
                and cached_mask.shape == source.shape):
            automatic_mask = cached_mask

    has_mask = automatic_mask is not None

    # Restore corrections for the current image only
    source_ref = getattr(canvas, "manual_vessel_source", lambda: None)

    if source_ref() is source:
        corrections = [
            {
                "mode": c["mode"],
                "points": list(c["points"])
            }
            for c in canvas.manual_vessel_corrections
        ]
    else:
        corrections = []

    # ----------------------------------------
    # Create window
    # ----------------------------------------

    win = tk.Toplevel(canvas)
    win.title("Manual Vessel Correction Editor")
    win.transient(canvas.winfo_toplevel())
    win.grab_set()

    # Display copy only.
    # Original processing image remains unchanged.
    original = Image.fromarray(np.clip(source, 0, 255).astype(np.uint8))
    size = min(750, win.winfo_screenheight() - 180, win.winfo_screenwidth() - 350)

    vw = vh = size
    base_scale = min(vw / w, vh / h)

    state = {
        "scale": base_scale,
        "ox": (vw - w * base_scale) / 2,
        "oy": (vh - h * base_scale) / 2,
        "points": [],
        "draft_mode": None,
        "pan_start": None,
        "redo_stack": []
    }

    mode = tk.StringVar(master=win, value="add")
    zoom_text = tk.StringVar(master=win, value="100%")
    status = tk.StringVar(master=win, value="")
    view_mode = tk.StringVar(master=win, value="overlay" if has_mask else "original")
    opacity = tk.DoubleVar(master=win, value=50.0)
    opacity_text = tk.StringVar(master=win, value="50%")
    mask_preview = None

    # ----------------------------------------
    # Window layout
    # ----------------------------------------

    frame = ttk.Frame(win, padding=10)
    frame.pack(fill="both", expand=True)

    toolbar = ttk.Frame(frame)
    toolbar.pack(fill="x", pady=(0, 10))

    view_toolbar = ttk.Frame(frame)
    view_toolbar.pack(fill="x", pady=(0, 8))

    body = ttk.Frame(frame)
    body.pack(fill="both", expand=True)

    preview = tk.Canvas(
        body,
        width=vw,
        height=vh,
        bg="#161616",
        cursor="crosshair",
        highlightthickness=0
    )

    preview.pack(side="left")

    panel = ttk.Frame(body, padding=12)
    panel.pack(side="right", anchor="n")

    ttk.Label(
        panel,
        text="Vessel Corrections",
        font=("Arial", 16, "bold")
    ).pack(anchor="w")

    ttk.Label(
        panel,
        text="Green outline: Add vessel",
        foreground="#16a34a"
    ).pack(anchor="w", pady=5)

    ttk.Label(
        panel,
        text="Red outline: Remove vessel",
        foreground="#dc2626"
    ).pack(anchor="w", pady=5)

    ttk.Label(
        panel,
        text=(
            "Click to place a point.\n"
            "Points connect automatically.\n"
            "Click the first point to close.\n"
            "Press Enter to finish.\n"
            "Scroll to zoom."
        ),
        wraplength=240
    ).pack(anchor="w", pady=10)

    listing = tk.Listbox(
        panel,
        width=28,
        height=8,
        exportselection=False
    )

    listing.pack(fill="x", pady=10)

    # ----------------------------------------
    # Coordinate conversion
    # ----------------------------------------

    def to_image(x, y):
        ix = (x - state["ox"]) / state["scale"]
        iy = (y - state["oy"]) / state["scale"]

        return (int(np.clip(ix, 0, w - 1)), int(np.clip(iy, 0, h - 1)))

    def to_canvas(x, y):
        return (x * state["scale"] + state["ox"], y * state["scale"] + state["oy"])

    # ----------------------------------------
    # Draw vessel outlines
    # ----------------------------------------

    def redraw_outlines():
        preview.delete("correction")
        preview.delete("draft")

        # Draw completed polygons
        for correction in corrections:
            coords = [value for point in correction["points"] for value in to_canvas(*point)]

            color = (
                "#00FF66"
                if correction["mode"] == "add"
                else "#FF4444"
            )

            preview.create_polygon(
                *coords,
                fill="",
                outline=color,
                width=2,
                tags="correction"
            )

        # Draw current unfinished polygon
        points = state["points"]

        if not points:
            return

        color = (
            "#00FF66"
            if state["draft_mode"] == "add"
            else "#FF4444"
        )

        coords = [value for point in points for value in to_canvas(*point)]

        # Connect points with straight lines
        if len(points) >= 2:
            preview.create_line(
                *coords,
                fill=color,
                width=2,
                tags="draft"
            )

        # Draw individual dots
        for i, (x, y) in enumerate(points):
            cx, cy = to_canvas(x, y)

            # First point is slightly larger
            radius = 5 if i == 0 else 3

            preview.create_oval(
                cx - radius,
                cy - radius,
                cx + radius,
                cy + radius,
                fill=color,
                outline="white" if i == 0 else color,
                tags="draft"
            )

    # ----------------------------------------
    # Render image
    # ----------------------------------------

    def update_mask_preview():
        """Rebuild only when committed polygons change, not on every pan/zoom."""
        nonlocal mask_preview
        if not has_mask:
            mask_preview = None
            return
        # Use exactly the same polygon application as the processing pipeline.
        # A private copy protects the cached mask even if the helper mutates input.
        if corrections:
            edited = apply_manual_vessels(automatic_mask.copy(), corrections)
        else:
            edited = automatic_mask
        mask_preview = Image.fromarray(edited)

    def render():
        s = state["scale"]

        # Use identical coordinates for both layers. Never resample the
        # processing image or mask itself; only transform the viewport.
        transform = (1 / s, 0, -state["ox"] / s, 0, 1 / s, -state["oy"] / s)
        view = view_mode.get()
        if view in ("binary", "overlay") and mask_preview is not None:
            mask_view = mask_preview.transform((vw, vh), Image.Transform.AFFINE, transform, resample=Image.Resampling.NEAREST, fillcolor=0).convert("L")
        else:
            mask_view = None

        if view == "binary" and mask_view is not None:
            displayed = mask_view
        else:
            displayed = original.transform((vw, vh), Image.Transform.AFFINE, transform, resample=Image.Resampling.BICUBIC, fillcolor=0)
            if view == "overlay" and mask_view is not None:
                alpha = max(0, min(100, opacity.get())) / 100.0
                coverage = mask_view.point([round(i * alpha) for i in range(256)])
                displayed = Image.composite(Image.new("RGB", (vw, vh), (0, 120, 255)), displayed.convert("RGB"), coverage)

        preview.photo = ImageTk.PhotoImage(displayed, master=win)
        preview.delete("image")

        preview.create_image(
            0,
            0,
            anchor="nw",
            image=preview.photo,
            tags="image"
        )

        preview.tag_lower("image")

        zoom_text.set(f"{s / base_scale * 100:.0f}%")

        redraw_outlines()

    # ----------------------------------------
    # Zoom functionality
    # ----------------------------------------

    def zoom_at(x, y, factor):
        old = state["scale"]

        # Maximum zoom: 5000%
        new = max(base_scale * 0.5, min(base_scale * 50, old * factor))

        # Keep image position under cursor
        ix = (x - state["ox"]) / old
        iy = (y - state["oy"]) / old

        state["scale"] = new

        state["ox"] = x - ix * new
        state["oy"] = y - iy * new

        render()

    def mouse_zoom(event):
        # Linux
        if getattr(event, "num", None) == 4:
            factor = 1.15

        elif getattr(event, "num", None) == 5:
            factor = 1 / 1.15

        # macOS and Windows
        elif event.delta > 0:
            factor = 1.15

        elif event.delta < 0:
            factor = 1 / 1.15

        else:
            return

        zoom_at(event.x, event.y, factor)

        return "break"

    def reset_zoom():
        state["scale"] = base_scale
        state["ox"] = (vw - w * base_scale) / 2
        state["oy"] = (vh - h * base_scale) / 2

        render()

    # ----------------------------------------
    # Place polygon points
    # ----------------------------------------

    def start_draw(event):
        preview.focus_set()

        # Pan mode
        if mode.get() == "pan":

            state["pan_start"] = (event.x, event.y)

            return

        # Ignore clicks outside actual image
        ix = (event.x - state["ox"]) / state["scale"]

        iy = (event.y - state["oy"]) / state["scale"]

        if not (0 <= ix < w and 0 <= iy < h):
            return

        point = to_image(event.x, event.y)

        points = state["points"]

        # Remember mode when starting a new polygon
        if not points:
            state["draft_mode"] = mode.get()

        # Check for closure BEFORE adding another point
        if len(points) >= 3:

            first_x, first_y = to_canvas(*points[0])

            distance = ((event.x - first_x)**2 + (event.y - first_y)**2)**0.5

            if distance <= 8:

                finish_polygon()
                return

        # New edits invalidate the redo history
        if not points or point != points[-1]:

            state["redo_stack"].clear()

            points.append(point)

        redraw_outlines()

        status.set(f"{len(points)} points placed")

    # ----------------------------------------
    # Pan functionality
    # ----------------------------------------

    def drag_draw(event):
        # Dragging is only used for panning
        if mode.get() != "pan":
            return

        if state["pan_start"] is None:
            return

        px, py = state["pan_start"]

        state["ox"] += event.x - px
        state["oy"] += event.y - py

        state["pan_start"] = (event.x, event.y)

        render()

    def finish_draw(event):
        # Mouse release does not close polygon
        state["pan_start"] = None

    # ----------------------------------------
    # Finish polygon
    # ----------------------------------------

    def finish_polygon(event=None):
        points = state["points"]

        # Polygon requires at least 3 points
        if len(set(points)) < 3:

            status.set("Place at least 3 points.")

            return "break"

        # Calculate polygon area
        area = abs(sum(points[i][0] * points[(i + 1) % len(points)][1] - points[(i + 1) % len(points)][0] * points[i][1] for i in range(len(points))))

        if area == 0:

            status.set("Invalid polygon.")

            return "break"

        # Ensure valid correction mode
        if state["draft_mode"] not in ("add", "remove"):

            status.set("Invalid correction mode.")

            return "break"

        # Clear redo history
        state["redo_stack"].clear()

        # Save completed polygon
        corrections.append({
            "mode": state["draft_mode"],
            "points": points.copy()
        })

        state["points"] = []
        state["draft_mode"] = None

        refresh()

        status.set("Vessel outline completed.")

        return "break"

    # ----------------------------------------
    # Cancel unfinished polygon
    # ----------------------------------------

    def cancel_polygon(event=None):
        state["redo_stack"].clear()

        state["points"] = []
        state["draft_mode"] = None

        redraw_outlines()

        status.set("Current polygon cancelled.")

        return "break"

    # ----------------------------------------
    # Refresh correction list
    # ----------------------------------------

    def refresh():
        listing.delete(0, "end")

        for i, correction in enumerate(corrections):

            label = (
                "Add vessel"
                if correction["mode"] == "add"
                else "Remove vessel"
            )

            listing.insert(
                "end",
                f"{i + 1}. {label} "
                f"({len(correction['points'])} points)"
            )

        status.set(f"{len(corrections)} corrections")

        update_mask_preview()
        render()

    # ----------------------------------------
    # Undo functionality
    # ----------------------------------------

    def undo(event=None):
        # Undo the last unfinished point
        if state["points"]:

            point = state["points"].pop()

            # Save point into redo history
            state["redo_stack"].append({
                "type": "point",
                "point": point,
                "mode": state["draft_mode"]
            })

            if not state["points"]:
                state["draft_mode"] = None

            redraw_outlines()

            status.set(f"{len(state['points'])} points placed")

        # Undo a completed polygon
        elif corrections:

            correction = corrections.pop()

            # Save polygon into redo history
            state["redo_stack"].append({
                "type": "polygon",
                "correction": correction
            })

            refresh()

        return "break"

    # ----------------------------------------
    # Redo functionality
    # ----------------------------------------

    def redo(event=None):
        if not state["redo_stack"]:
            status.set("Nothing to redo.")

            return "break"

        action = state["redo_stack"].pop()

        # Restore an undone point
        if action["type"] == "point":
            state["draft_mode"] = action["mode"]

            state["points"].append(action["point"])

            if mode.get() != "pan":
                mode.set(action["mode"])

            redraw_outlines()

            status.set(f"{len(state['points'])} points placed")

        # Restore an undone polygon
        elif action["type"] == "polygon":
            corrections.append(
                action["correction"]
            )

            refresh()

            status.set("Polygon restored.")

        return "break"

    # ----------------------------------------
    # Delete selected correction
    # ----------------------------------------

    def delete_selected():
        selected = listing.curselection()

        if selected:
            state["redo_stack"].clear()

            corrections.pop(selected[0])

            refresh()

    # ----------------------------------------
    # Clear all corrections
    # ----------------------------------------

    def clear_all():
        confirmed = messagebox.askyesno(
            "Clear Corrections",
            "Remove all vessel corrections?",
            parent=win
        )

        if not confirmed:
            return

        state["redo_stack"].clear()

        corrections.clear()

        state["points"] = []
        state["draft_mode"] = None

        refresh()

    # ----------------------------------------
    # Change drawing mode
    # ----------------------------------------

    def change_mode():
        state["pan_start"] = None

        # Preserve unfinished polygon
        if state["points"]:

            # Allow pan, but prevent changing
            # from Add to Remove midway
            if (mode.get() != "pan" and mode.get() != state["draft_mode"]):

                mode.set(state["draft_mode"])

                status.set(
                    "Finish or cancel the "
                    "current polygon first."
                )

        preview.config(
            cursor=(
                "fleur"
                if mode.get() == "pan"
                else "crosshair"
            )
        )

        redraw_outlines()

    # ----------------------------------------
    # Apply corrections
    # ----------------------------------------

    def apply():
        # Prevent losing unfinished polygon
        if state["points"]:
            messagebox.showwarning(
                "Unfinished Polygon",
                "Finish or cancel the current "
                "polygon first.",
                parent=win
            )

            return

        # Ensure the source image has not changed
        if getattr(canvas, "original_img", None) is not source:
            messagebox.showwarning(
                "Image changed",
                "Please reopen the editor.",
                parent=win
            )

            win.destroy()
            return

        # Store corrections for binarisation
        canvas.manual_vessel_corrections = [
            {
                "mode": c["mode"],
                "points": list(c["points"])
            }
            for c in corrections
        ]

        canvas.manual_vessel_source = weakref.ref(
            source
        )

        print(f"Saved {len(corrections)} ""manual vessel corrections.")

        win.destroy()

    # ----------------------------------------
    # Toolbar
    # ----------------------------------------

    for label, value in [
        ("Add Vessel", "add"),
        ("Remove Vessel", "remove"),
        ("Pan", "pan")
    ]:

        ttk.Radiobutton(
            toolbar,
            text=label,
            variable=mode,
            value=value,
            command=change_mode
        ).pack(side="left", padx=5)

    # Zoom in button
    ttk.Button(
        toolbar,
        text="+",
        width=3,
        command=lambda: zoom_at(
            vw / 2,
            vh / 2,
            1.25
        )
    ).pack(side="left", padx=3)

    # Zoom out button
    ttk.Button(
        toolbar,
        text="-",
        width=3,
        command=lambda: zoom_at(
            vw / 2,
            vh / 2,
            1 / 1.25
        )
    ).pack(side="left", padx=3)

    # Reset zoom button
    ttk.Button(
        toolbar,
        text="Reset Zoom",
        command=reset_zoom
    ).pack(side="left", padx=5)

    # Display zoom percentage
    ttk.Label(
        toolbar,
        textvariable=zoom_text
    ).pack(side="left", padx=5)

    # ----------------------------------------
    # Viewing modes (independent of drawing mode)
    # ----------------------------------------

    def change_view():
        opacity_scale.configure(
            state="normal" if has_mask and view_mode.get() == "overlay"
            else "disabled"
        )
        render()

    def change_opacity(value):
        opacity_text.set(f"{float(value):.0f}%")
        if view_mode.get() == "overlay":
            render()

    ttk.Label(view_toolbar, text="View:").pack(side="left", padx=(0, 4))
    for label, value in [("Original", "original"),
                         ("Binary", "binary"), ("Overlay", "overlay")]:
        button = ttk.Radiobutton(
            view_toolbar, text=label, variable=view_mode,
            value=value, command=change_view
        )
        if value != "original" and not has_mask:
            button.state(["disabled"])
        button.pack(side="left", padx=4)

    ttk.Label(view_toolbar, text="Opacity:").pack(side="left", padx=(12, 3))
    opacity_scale = ttk.Scale(
        view_toolbar, from_=0, to=100, variable=opacity,
        command=change_opacity, length=130
    )
    opacity_scale.pack(side="left")
    ttk.Label(view_toolbar, textvariable=opacity_text, width=5).pack(side="left")
    if not has_mask:
        opacity_scale.configure(state="disabled")

    mask_note = (
        "Preview: last automatic mask + completed edits. "
        "Reprocess after Apply Corrections to update biomarkers."
        if has_mask else
        "No automatic mask for this image/mode. Run Start Processing "
        "with Prebinary off, then reopen for Binary and Overlay views."
    )
    ttk.Label(frame, text=mask_note, wraplength=vw + 240).pack(
        side="bottom", anchor="w", pady=(4, 0)
    )

    # ----------------------------------------
    # Panel buttons
    # ----------------------------------------

    for text, command in [
        ("Finish Polygon", finish_polygon),
        ("Undo", undo),
        ("Redo", redo),
        ("Cancel Polygon", cancel_polygon),
        ("Delete Selected", delete_selected),
        ("Clear All", clear_all),
        ("Apply Corrections", apply),
        ("Cancel", win.destroy)
    ]:

        ttk.Button(
            panel,
            text=text,
            command=command
        ).pack(fill="x", pady=4)

    ttk.Label(
        panel,
        textvariable=status,
        wraplength=240
    ).pack(pady=10)

    # ----------------------------------------
    # Mouse bindings
    # ----------------------------------------

    preview.bind("<ButtonPress-1>", start_draw)
    preview.bind("<B1-Motion>", drag_draw)
    preview.bind( "<ButtonRelease-1>", finish_draw)
    preview.bind("<MouseWheel>", mouse_zoom)

    # Linux scroll bindings
    preview.bind("<Button-4>", mouse_zoom)
    preview.bind("<Button-5>", mouse_zoom)

    # ----------------------------------------
    # Keyboard shortcuts
    # ----------------------------------------

    win.bind("<Return>", finish_polygon)
    win.bind("<Escape>",cancel_polygon)

    # Windows and Linux shortcuts
    win.bind("<Control-z>", undo)
    win.bind("<Control-y>", redo)
    win.bind("<Control-Shift-Z>", redo)

    # macOS shortcuts
    if win.tk.call("tk", "windowingsystem") == "aqua":
        win.bind("<Command-z>", undo)
        win.bind("<Command-y>", redo)
        win.bind("<Command-Shift-Z>", redo)

    # ----------------------------------------
    # Initial display
    # ----------------------------------------
    refresh()