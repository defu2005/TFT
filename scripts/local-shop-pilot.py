#!/usr/bin/env python3
"""Run and verify a five-sample, local-only Tk shop feedback pilot."""

import argparse
import json
import runpy
import sys
import tkinter as tk
from contextlib import redirect_stdout, suppress
from pathlib import Path

from PIL import Image, ImageTk


INITIAL_GOLD = 5
PRICES = (1, 2, 3, 1, 1)
SAMPLES = 5
SIZE = (1280, 720)
EMPTY_BOX = (634, 616, 766, 719)
GOLD_BOX = (666, 585, 708, 610)
GOLD_FRAMES = {4: 1490, 3: 1110, 2: 1200}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shop-dir", required=True, type=Path)
    parser.add_argument("--gold-dir", required=True, type=Path)
    parser.add_argument("--checkpoint", required=True, type=Path)
    parser.add_argument("--evidence-dir", required=True, type=Path)
    parser.add_argument("--wsl-distro", default="Ubuntu-24.04")

    return parser.parse_args()


def load_image(path):
    with Image.open(path) as source:
        image = source.convert("RGB")

    require(image.size == SIZE, f"Unexpected image size: {path}")
    return image


def write_json(path, value):
    path.write_text(
        json.dumps(value, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def read_jsonl(path):
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def verify(out):
    rows = read_jsonl(out / "output.jsonl")
    fixture = json.loads(
        (out / "fixture.json").read_text(encoding="utf-8")
    )

    require(len(rows) == SAMPLES, f"Expected {SAMPLES} samples")
    require(
        len({row["frame"] for row in rows}) == SAMPLES,
        "Duplicate sample frames",
    )
    require(not fixture["errors"], f"Fixture errors: {fixture['errors']}")

    clicks = fixture["clicks"]
    require(len(clicks) == 2, f"Expected two fixture buys, got {clicks}")

    expected = []
    remaining = INITIAL_GOLD
    purchased = set()

    for click in clicks:
        slot = click["slot"]

        require(1 <= slot <= len(PRICES), f"Invalid slot: {slot}")
        require(slot not in purchased, f"Repeated purchase: slot {slot}")
        require(click["goldBefore"] == remaining, "Gold continuity error")
        require(click["price"] == PRICES[slot - 1], "Wrong fixture price")

        remaining -= PRICES[slot - 1]

        require(remaining in GOLD_FRAMES, "Unsupported fixture balance")
        require(click["goldAfter"] == remaining, "Fixture gold mismatch")

        purchased.add(slot)
        expected.append((slot, remaining))

    require(fixture["finalGold"] == remaining, "Final gold mismatch")

    executions = 0
    receipts = []
    statuses = []

    for row in rows:
        executed = row["executed"]
        require(type(executed) is bool, "Expected boolean executed field")
        executions += int(executed)

        plan = row.get("shopPlan") or {}
        outcome = plan.get("observedOutcome") or {}
        status = outcome.get("status")
        statuses.append(status)

        if status != "matches_proposal":
            continue

        slot = outcome["observedSlot"]
        gold = outcome["goldAfter"]
        receipts.append((slot, gold))

        require(
            len(receipts) <= executions,
            "Observed receipt without a preceding or current execution",
        )

    require(executions == 2, f"Expected two executions, got {executions}")
    require(
        len(receipts) == 2,
        f"Expected two confirmed receipts, got {receipts}; "
        f"observed statuses: {statuses}",
    )
    require(len(set(receipts)) == 2, "Duplicate receipts")
    require(len({slot for slot, _ in receipts}) == 2, "Repeated receipt slot")

    # Compare against actual Tk callbacks, never a predetermined buy order.
    require(
        receipts == expected,
        f"Receipt mismatch: student={receipts}, fixture={expected}",
    )

    summary = json.loads(
        (out / "log" / "summary.json").read_text(encoding="utf-8")
    )
    counts = summary["counts"]
    require(isinstance(counts, dict), "Invalid evidence summary counts")

    if "executed" in counts:
        require(counts["executed"] == executions, "Summary execution mismatch")

    return {
        "status": "passed",
        "samples": len(rows),
        "executed": executions,
        "receipts": receipts,
        "finalGold": remaining,
        "counts": counts,
        "evidenceDir": str(out),
    }


def run_pilot(args):
    shop_dir = args.shop_dir.resolve()
    gold_dir = args.gold_dir.resolve()
    checkpoint = args.checkpoint.resolve()
    out = args.evidence_dir.resolve()
    runner = Path(__file__).resolve().with_name("window-student.py")
    reference = shop_dir / "100.png"

    require(runner.is_file(), f"Missing runner: {runner}")
    require(checkpoint.is_file(), f"Missing checkpoint: {checkpoint}")

    image = load_image(reference)
    empty = load_image(shop_dir / "103.png").crop(EMPTY_BOX)

    gold_patches = {
        balance: load_image(gold_dir / f"f{frame}.png").crop(GOLD_BOX)
        for balance, frame in GOLD_FRAMES.items()
    }

    # Never reuse evidence from an earlier pilot.
    out.mkdir(parents=True, exist_ok=False)

    gold = INITIAL_GOLD
    prices = list(PRICES)
    clicks = []
    errors = []
    root = None
    original_argv = sys.argv

    try:
        root = tk.Tk()
        root.title("TFT local shop feedback")
        root.resizable(False, False)

        canvas = tk.Canvas(
            root,
            width=SIZE[0],
            height=SIZE[1],
            highlightthickness=0,
            borderwidth=0,
        )
        canvas.pack()

        photo = ImageTk.PhotoImage(image, master=root)
        canvas.create_image(0, 0, image=photo, anchor="nw")

        def click(event):
            nonlocal gold

            try:
                slot = round((event.x - 417) / 134.7)

                require(
                    0 <= slot < len(prices) and 620 <= event.y < SIZE[1],
                    f"Click outside shop: ({event.x}, {event.y})",
                )

                price = prices[slot]
                require(price is not None, f"Slot {slot + 1} already bought")

                remaining = gold - price
                require(
                    remaining in GOLD_FRAMES,
                    f"Unsupported balance: {gold} - {price} = {remaining}; "
                    "fixture supports only 2, 3 or 4 gold",
                )

                # Update the actual canvas pixels consumed by the student.
                image.paste(
                    empty,
                    (634 + round((slot - 2) * 134.7), 616),
                )
                image.paste(gold_patches[remaining], GOLD_BOX[:2])
                photo.paste(image)

                clicks.append({
                    "slot": slot + 1,
                    "price": price,
                    "goldBefore": gold,
                    "goldAfter": remaining,
                })

                prices[slot] = None
                gold = remaining
                canvas.update_idletasks()

            except Exception as exc:
                # Tk may swallow callback exceptions. Record every failure
                # explicitly so a later successful purchase cannot hide it.
                errors.append(str(exc))

        canvas.bind("<ButtonRelease-1>", click)
        root.update()

        sys.argv = [
            "window-student",
            "--window-handle", str(canvas.winfo_id()),
            "--checkpoint", str(checkpoint),
            "--samples", str(SAMPLES),
            "--planning-reference", str(reference),
            "--self-planning",
            "--view-box", "900", "181", "982", "315",
            "--phase-box", "500", "146", "590", "209",
            "--wsl-distro", args.wsl_distro,
            "--evidence-dir", str(out / "log"),
        ]

        # Use the real window-student capture path and local Tk canvas.
        # No Riot window, native input injection, or fabricated observations.
        with (out / "output.jsonl").open("w", encoding="utf-8") as stream:
            with redirect_stdout(stream):
                student = runpy.run_path(str(runner))
                student["main"](local_canvas=canvas)

    finally:
        sys.argv = original_argv

        if root is not None:
            with suppress(tk.TclError):
                root.destroy()

        write_json(out / "fixture.json", {
            "initialGold": INITIAL_GOLD,
            "initialPrices": list(PRICES),
            "finalGold": gold,
            "remainingPrices": prices,
            "clicks": clicks,
            "errors": errors,
        })

    result = verify(out)
    write_json(out / "verification.json", result)
    return result


def main():
    args = parse_args()

    try:
        result = run_pilot(args)
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
